"""Offline firmware inspection, extraction, analysis and local WebUI preview."""

import argparse
import json
from pathlib import Path
import re
import shutil
from zipfile import BadZipFile

from routerlab.analyze import analyze_extraction
from routerlab.cpio import extract_newc
from routerlab.deploy import (
    assess_deployment_readiness,
    assess_nexa_on_device_preflight,
    assess_rollback_readiness,
    register_rollback_image,
)
from routerlab.extend import analyze_extension_surface
from routerlab.overlay import (
    apply_overlays,
    build_preview_from_experiment,
    create_experiment,
    rebuild_experimental_partitions,
    seed_overlay_from_directory,
)
from routerlab.acquire import acquire_firmware
from routerlab.diagnostics import (
    collect_readonly_backup_inventory,
    diagnose_router,
    discover_routers,
    prompt_router_credentials,
)
from routerlab.live import build_carrier_unlock_checklist, build_live_report
from routerlab.devices import DEVICES, PRIMARY_DEVICE_ID, on_device_capability_catalog
from routerlab.package import validate_extraction_roundtrips, validate_update_image
from routerlab.platforms import balong
from routerlab.splice import webui_only_dry_run
from routerlab.trust import analyze_trust_chain, compare_payloads
from routerlab.webui import decompress_tree, inventory_apis, serve_preview


def _workspace() -> Path:
    workspace = Path(__file__).resolve().parents[1] / ".local"
    workspace.mkdir(mode=0o700, exist_ok=True)
    if workspace.is_symlink():
        raise ValueError(".local must be a private directory, not a symlink")
    return workspace


def _run_dir(name: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", name):
        raise ValueError(
            "start the run name with a letter or digit and use at most 64 ASCII letters, "
            "digits, dots, hyphens or underscores"
        )
    return _workspace() / name


def _experiment_dir(name: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", name):
        raise ValueError("invalid experiment name")
    root = _workspace() / "experiments"
    root.mkdir(mode=0o700, exist_ok=True)
    return root / name


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    path.chmod(0o600)


def _rematerialize(run: Path) -> dict:
    summary = []
    for name in ("System", "APP", "WEBUI"):
        payload = run / f"{name}.bin"
        if not payload.is_file():
            continue
        target = run / name
        if target.exists():
            shutil.rmtree(target)
        info = extract_newc(payload.read_bytes(), target)
        summary.append({
            "name": name,
            "regular_files": info["regular_files"],
            "directories": info["directories"],
            "symlinks": info["symlinks"],
            "skipped": len(info["skipped_entries"]),
            "manifest": info["manifest"],
        })
    return {"schema_version": 1, "trees": summary}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", required=True, choices=DEVICES)
    parser.add_argument("input", nargs="?", type=Path, help="firmware sample or extraction run directory")
    parser.add_argument("--extract", metavar="RUN", help="extract to a new .local/RUN directory")
    parser.add_argument("--analyze", metavar="RUN", help="analyze an existing .local/RUN extraction")
    parser.add_argument("--validate", metavar="RUN", help="validate CPIO and filesystem round-trips for .local/RUN")
    parser.add_argument(
        "--validate-image",
        action="store_true",
        help="validate CRC blocks and reconstruct the recorded update image",
    )
    parser.add_argument(
        "--reconstruct-image",
        metavar="OUT",
        type=Path,
        help="write an unmodified reconstructed image to OUT and verify SHA-256",
    )
    parser.add_argument("--rematerialize", metavar="RUN", help="rebuild filesystem trees with manifests from *.bin")
    parser.add_argument("--trust-report", metavar="RUN", help="write trust-chain analysis for RUN and optional image")
    parser.add_argument("--compare-payloads", nargs=2, metavar=("ORIGINAL", "EXPERIMENTAL"), type=Path)
    parser.add_argument("--experiment", metavar="NAME", help="create experiment NAME")
    parser.add_argument("--from-run", metavar="RUN", help="base extraction run for --experiment")
    parser.add_argument("--seed-overlay", metavar="DIR", type=Path, help="prototype overlay directory to seed")
    parser.add_argument("--experiment-apply", metavar="NAME", help="apply overlays and rebuild experimental payloads")
    parser.add_argument("--experiment-preview", metavar="NAME", help="serve experiment preview on localhost")
    parser.add_argument("--deployment-readiness", metavar="NAME", help="assess experiment deployment readiness")
    parser.add_argument(
        "--webui-splice",
        metavar="NAME",
        help="non-deployable WEBUI-only container splice using experiment NAME and original image input",
    )
    parser.add_argument(
        "--diagnose",
        metavar="URL",
        help="optional read-only diagnostics against a private LAN router HTTP URL",
    )
    parser.add_argument(
        "--discover-router",
        action="store_true",
        help="probe common LAN gateways and suggest a device adapter (read-only)",
    )
    parser.add_argument(
        "--prompt-credentials",
        action="store_true",
        help="prompt for router admin user/password via TTY getpass (never store)",
    )
    parser.add_argument(
        "--backup-inventory",
        metavar="URL",
        help="read-only identity/config snapshot inventory against a private LAN URL",
    )
    parser.add_argument(
        "--rollback-readiness",
        action="store_true",
        help="scan .local for a live-matching rollback UPDATE.BIN; reject known 21.321 traps",
    )
    parser.add_argument(
        "--register-rollback",
        metavar="PATH",
        type=Path,
        help="verify and register a local free UPDATE.BIN as 21.333 rollback material (never flashes)",
    )
    parser.add_argument(
        "--on-device-capabilities",
        action="store_true",
        help="list per-adapter Nexa Router OS / on-device runtime capability profiles",
    )
    parser.add_argument(
        "--nexa-preflight",
        nargs="?",
        const="",
        metavar="URL",
        help="aggregate Nexa Router OS on-device install gates (optional live URL for shell/SIM probe)",
    )
    parser.add_argument(
        "--live-report",
        metavar="URL",
        help="authenticated read-only live report: connectivity, API inventory, extensions/backup",
    )
    parser.add_argument(
        "--carrier-unlock-checklist",
        metavar="URL",
        help="read-only SLT/carrier unlock eligibility checklist (never posts verify-simlock)",
    )
    parser.add_argument(
        "--acquire-firmware",
        action="store_true",
        help="search free Huawei/public sources and verify a matching UPDATE.BIN into .local/",
    )
    parser.add_argument(
        "--acquire-from",
        metavar="PATH",
        type=Path,
        help="import a free local firmware download into .local/ and verify provenance",
    )
    parser.add_argument(
        "--router-url",
        metavar="URL",
        help="optional LAN router URL for read-only online-update metadata during acquisition",
    )
    parser.add_argument(
        "--max-tds-probes",
        type=int,
        default=120,
        help="cap official TDS HEAD/GET probes during --acquire-firmware (default 120)",
    )
    parser.add_argument(
        "--diagnostics-file",
        type=Path,
        help="prior .local diagnostics JSON for preview/readiness (never commit)",
    )
    parser.add_argument("--webui-inventory", metavar="RUN", help="build WebUI API inventory for .local/RUN")
    parser.add_argument(
        "--webui-preview",
        metavar="RUN",
        help="decompress WebUI and serve a localhost mock preview for .local/RUN",
    )
    parser.add_argument("--preview-port", type=int, default=8765)
    parser.add_argument("--extension-report", metavar="RUN", help="summarize custom-software evidence for .local/RUN")
    parser.add_argument(
        "--customization-map",
        metavar="RUN",
        help="map independently customizable APP/WEBUI components for .local/RUN",
    )
    args = parser.parse_args()
    device = DEVICES[args.device]
    repo = Path(__file__).resolve().parents[1]

    try:
        report: dict
        if args.extract is not None:
            if args.input is None:
                raise ValueError("extraction requires a firmware sample path")
            report = device.inspect(args.input)
            if report["kind"] != "update-image":
                raise ValueError("extraction requires the standalone update image")
            destination = _run_dir(args.extract)
            destination.mkdir(mode=0o700)
            try:
                device.extract(args.input, destination, report)
                _write_json(destination / "architecture.json", report)
            except BaseException:
                shutil.rmtree(destination)
                raise
        elif args.analyze is not None:
            report = analyze_extraction(_run_dir(args.analyze))
            _write_json(_run_dir(args.analyze) / "architecture-map.json", report)
        elif args.validate is not None:
            report = validate_extraction_roundtrips(_run_dir(args.validate))
            _write_json(_run_dir(args.validate) / "cpio-roundtrip.json", report)
        elif args.reconstruct_image is not None:
            if args.input is None:
                raise ValueError("image reconstruction requires a firmware sample path")
            image = next(sample for sample in device.SAMPLES if sample.kind == "update-image")
            data = args.input.read_bytes()
            if len(data) != image.size or __import__("hashlib").sha256(data).hexdigest() != image.sha256:
                raise ValueError("input does not match the recorded sample")
            rebuilt, details = balong.reconstruct_image(data)
            out = args.reconstruct_image
            if out.exists():
                raise FileExistsError("refusing to overwrite reconstructed image")
            out.write_bytes(rebuilt)
            out.chmod(0o600)
            report = {**details, "written": str(out), "deployable": False}
        elif args.validate_image:
            if args.input is None:
                raise ValueError("image validation requires a firmware sample path")
            image = next(sample for sample in device.SAMPLES if sample.kind == "update-image")
            report = validate_update_image(args.input, image.sha256, image.size)
            out = _workspace() / "image-validation.json"
            _write_json(out, report)
            report["written"] = str(out)
        elif args.rematerialize is not None:
            report = _rematerialize(_run_dir(args.rematerialize))
            _write_json(_run_dir(args.rematerialize) / "rematerialize.json", report)
        elif args.trust_report is not None:
            run = _run_dir(args.trust_report)
            image_path = args.input if args.input is not None else None
            report = analyze_trust_chain(image_path=image_path, run_dir=run)
            _write_json(run / "trust-report.json", report)
        elif args.compare_payloads is not None:
            left, right = args.compare_payloads
            report = compare_payloads(left, right)
            out = _workspace() / "payload-compare.json"
            _write_json(out, report)
            report["written"] = str(out)
        elif args.experiment is not None:
            if args.from_run is None:
                raise ValueError("--experiment requires --from-run")
            exp = _experiment_dir(args.experiment)
            report = create_experiment(_run_dir(args.from_run), exp)
            if args.seed_overlay is not None:
                seeded = seed_overlay_from_directory(exp, "WEBUI", args.seed_overlay)
                report["seeded"] = seeded
            report["path"] = str(exp)
        elif args.experiment_apply is not None:
            exp = _experiment_dir(args.experiment_apply)
            meta = json.loads((exp / "meta.json").read_text(encoding="utf-8"))
            base = _run_dir(meta["base_run"])
            applied = apply_overlays(exp)
            rebuilt = rebuild_experimental_partitions(exp, base)
            report = {"deployable": False, "apply": applied, "rebuild": rebuilt}
        elif args.experiment_preview is not None:
            exp = _experiment_dir(args.experiment_preview)
            preview = build_preview_from_experiment(exp)
            diag = args.diagnostics_file or (_workspace() / "diagnostics-readonly.json")
            serve_preview(
                preview,
                port=args.preview_port,
                diagnostics_report=diag if diag.is_file() else None,
            )
            return
        elif args.deployment_readiness is not None:
            exp = _experiment_dir(args.deployment_readiness)
            trust = None
            base_name = json.loads((exp / "meta.json").read_text(encoding="utf-8")).get("base_run")
            if base_name:
                trust_path = _run_dir(base_name) / "trust-report.json"
                if trust_path.is_file():
                    trust = json.loads(trust_path.read_text(encoding="utf-8"))
            hardware_identity = None
            diag_path = args.diagnostics_file or (_workspace() / "diagnostics-readonly.json")
            if diag_path.is_file():
                diag = json.loads(diag_path.read_text(encoding="utf-8"))
                summary = diag.get("summary") or {}
                comparison = (diag.get("hardware_report") or {}).get("comparison") or {}
                hardware_identity = {
                    "device_name": summary.get("device_name"),
                    "software_version": summary.get("software_version"),
                    "hardware_version": summary.get("hardware_version"),
                    "compatible_with_offline_sample": comparison.get(
                        "compatible_with_offline_sample"
                    ),
                    "compatible_with_adapter_baseline": comparison.get(
                        "compatible_with_adapter_baseline"
                    ),
                    "device_id": diag.get("device_id") or comparison.get("device_id"),
                    "data_source": "real_device",
                    "offline_firmware_sample_registered": comparison.get(
                        "offline_firmware_sample_registered"
                    ),
                }
            report = assess_deployment_readiness(
                experiment=exp,
                trust_report=trust,
                recovery_doc_exists=(repo / "docs" / "recovery-b310s-925.md").is_file(),
                webui_update_research_exists=(repo / "docs" / "webui-update-research.md").is_file(),
                hardware_identity=hardware_identity,
            )
            _write_json(exp / "reports" / "deployment-readiness.json", report)
        elif args.webui_splice is not None:
            if args.input is None:
                raise ValueError("--webui-splice requires the original update image as input")
            exp = _experiment_dir(args.webui_splice)
            payload = exp / "experimental" / "WEBUI.bin"
            if not payload.is_file():
                raise ValueError("run --experiment-apply first to produce experimental/WEBUI.bin")
            out_dir = exp / "container-dry-run"
            out_dir.mkdir(mode=0o700, exist_ok=True)
            report = webui_only_dry_run(
                args.input,
                payload,
                out_dir / "EXPERIMENTAL-NON-DEPLOYABLE-webui-splice.BIN",
                out_dir / "binary-comparison.json",
            )
        elif args.discover_router:
            report = discover_routers()
            out = _workspace() / "router-discovery.json"
            _write_json(out, report)
            report = {**report, "written": str(out), "primary_device_id": PRIMARY_DEVICE_ID}
        elif args.backup_inventory is not None:
            username = None
            password = None
            if args.prompt_credentials:
                username, password = prompt_router_credentials()
            dest = _workspace() / "backups" / f"readonly-{device.DEVICE}"
            report = collect_readonly_backup_inventory(
                args.backup_inventory,
                dest,
                username=username,
                password=password,
                device_module=device,
            )
            username = None
            password = None
        elif args.rollback_readiness:
            report = assess_rollback_readiness(_workspace())
            out = _workspace() / "rollback-readiness.json"
            _write_json(out, report)
            report = {**report, "written": str(out)}
        elif args.register_rollback is not None:
            report = register_rollback_image(_workspace(), args.register_rollback)
            out = _workspace() / "rollback-register.json"
            _write_json(out, report)
            report = {**report, "written": str(out)}
        elif args.on_device_capabilities:
            report = on_device_capability_catalog()
            out = _workspace() / "on-device-capabilities.json"
            _write_json(out, report)
            report = {**report, "written": str(out)}
        elif args.nexa_preflight is not None:
            url = args.nexa_preflight or None
            if url == "":
                url = None
            report = assess_nexa_on_device_preflight(
                repo,
                _workspace(),
                router_url=url,
            )
            out = _workspace() / "nexa-on-device-preflight.json"
            _write_json(out, report)
            report = {**report, "written": str(out)}
        elif args.carrier_unlock_checklist is not None:
            username = None
            password = None
            if args.prompt_credentials:
                username, password = prompt_router_credentials()
            report = build_carrier_unlock_checklist(
                args.carrier_unlock_checklist,
                username=username,
                password=password,
                workspace=_workspace(),
                device_module=device,
            )
            username = None
            password = None
        elif args.live_report is not None:
            username = None
            password = None
            if args.prompt_credentials:
                username, password = prompt_router_credentials()
            webui_seed = None
            hist = _workspace() / "b310s-925-21.321.03.01.1226" / "WEBUI"
            if hist.is_dir():
                webui_seed = hist
            report = build_live_report(
                args.live_report,
                username=username,
                password=password,
                workspace=_workspace(),
                device_module=device,
                webui_seed=webui_seed,
            )
            username = None
            password = None
        elif args.acquire_firmware or args.acquire_from is not None:
            username = None
            password = None
            if args.prompt_credentials and args.router_url:
                username, password = prompt_router_credentials()
            report = acquire_firmware(
                device,
                _workspace(),
                router_url=args.router_url,
                username=username,
                password=password,
                local_candidate=args.acquire_from,
                max_tds_probes=max(1, args.max_tds_probes),
            )
            username = None
            password = None
        elif args.diagnose is not None:
            username = None
            password = None
            if args.prompt_credentials:
                username, password = prompt_router_credentials()
            report = diagnose_router(
                args.diagnose,
                username=username,
                password=password,
                device_module=device,
            )
            # Clear local credential variables immediately after the call.
            username = None
            password = None
            out = _workspace() / "diagnostics-readonly.json"
            _write_json(out, report)
            device_out = _workspace() / f"diagnostics-readonly-{device.DEVICE}.json"
            _write_json(device_out, report)
            hw_out = _workspace() / "hardware-compatibility.json"
            _write_json(hw_out, report.get("hardware_report") or {})
            hw_device = _workspace() / f"hardware-compatibility-{device.DEVICE}.json"
            _write_json(hw_device, report.get("hardware_report") or {})
            report = {
                "written": str(out),
                "device_report_written": str(device_out),
                "hardware_report_written": str(hw_out),
                "data_source": "real_device",
                "device_id": getattr(device, "DEVICE", None),
                "suggested_device_id": report.get("suggested_device_id"),
                "credentials_stored": False,
                "authenticated": report.get("authenticated"),
                "detection": report.get("detection"),
                "summary": (report.get("hardware_report") or {}).get("summary"),
                "comparison": (report.get("hardware_report") or {}).get("comparison"),
                "sim_lock_research": (report.get("hardware_report") or {}).get("sim_lock_research"),
                "management_interfaces": (report.get("hardware_report") or {}).get(
                    "management_interfaces"
                ),
                "next_physical_steps": (report.get("hardware_report") or {}).get(
                    "next_physical_steps"
                ),
                "errors": report.get("errors"),
                "deployable": False,
            }
        elif args.webui_inventory is not None:
            run = _run_dir(args.webui_inventory)
            report = inventory_apis(run / "WEBUI")
            _write_json(run / "webui-api-inventory.json", report)
        elif args.webui_preview is not None:
            run = _run_dir(args.webui_preview)
            preview = run / "webui-preview"
            if not preview.exists():
                decompress_tree(run / "WEBUI", preview)
            diag = args.diagnostics_file or (_workspace() / "diagnostics-readonly.json")
            serve_preview(
                preview,
                port=args.preview_port,
                diagnostics_report=diag if diag.is_file() else None,
            )
            return
        elif args.extension_report is not None:
            report = analyze_extension_surface(_run_dir(args.extension_report))
            _write_json(_run_dir(args.extension_report) / "extension-report.json", report)
        elif args.customization_map is not None:
            from routerlab.customize import map_customizable_components

            report = map_customizable_components(_run_dir(args.customization_map))
            _write_json(_run_dir(args.customization_map) / "customization-map.json", report)
        else:
            if args.input is None:
                raise ValueError("provide an input sample or an analysis flag")
            report = device.inspect(args.input)
    except (OSError, ValueError, BadZipFile, FileExistsError) as error:
        parser.exit(1, f"Inspection failed: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
