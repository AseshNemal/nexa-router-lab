"""Deployment-readiness assessment. Blocks deployment by default."""

from __future__ import annotations

from pathlib import Path
import hashlib
import json
import socket
import tarfile


# Offline research sample 21.321.03.01.1226 — must never be treated as live 21.333 rollback.
KNOWN_OFFLINE_21_321_SHA256 = (
    "97efdeb169590ce672cca6e7e3fc6be4e7067684d916d61e06534692a7d35c18"
)

NEXA_STAGE_REQUIRED = (
    "bin/nexa-probe-arm32",
    "scripts/nexa-bootstrap.sh",
    "scripts/nexa-install.sh",
    "scripts/nexa-verify-on-device.sh",
    "scripts/nexa-choose-root.sh",
    "scripts/nexa-vpn-l2tp.sh",
    "scripts/nexa-v2ray.sh",
    "scripts/nexa-net-custom.sh",
    "scripts/nexa-net-verify.sh",
    "scripts/nexa-persist.sh",
    "scripts/nexa-post-shell.sh",
    "scripts/nexa-fetch-install.sh",
    "scripts/nexa-sim-snapshot.sh",
    "scripts/nexa-backup-on-device.sh",
    "scripts/nexa-apn-prepare.sh",
    "admin/nexa-admin.sh",
    "admin/www/cgi-bin/status.cgi",
)


REQUIRED_GATES = (
    "sample_authenticated",
    "hardware_identity_verified",
    "partition_crc_validated",
    "cryptographic_signature_strategy",
    "install_interface_verified",
    "backup_requirements_met",
    "recovery_procedure_verified",
    "rollback_image_available",
    "explicit_operator_approval",
)


def assess_deployment_readiness(
    *,
    experiment: Path | None = None,
    trust_report: dict | None = None,
    recovery_doc_exists: bool = False,
    webui_update_research_exists: bool = False,
    hardware_identity: dict | None = None,
) -> dict:
    """Return a blocked readiness report unless every gate is explicitly satisfied."""
    gates = {name: {"status": "unverified", "blocks_deployment": True} for name in REQUIRED_GATES}

    if trust_report:
        if trust_report.get("all_partition_crc_ok"):
            gates["partition_crc_validated"] = {
                "status": "verified_offline",
                "blocks_deployment": False,
            }
        if trust_report.get("image_sha256"):
            gates["sample_authenticated"] = {
                "status": "hash_matched_recorded_sample",
                "blocks_deployment": False,
            }
        sigs = trust_report.get("embedded_signatures") or []
        gates["cryptographic_signature_strategy"] = {
            "status": "signature_blob_observed_but_regeneration_unavailable"
            if sigs
            else "no_signature_blob_observed",
            "blocks_deployment": True,
            "detail": sigs,
        }

    if recovery_doc_exists:
        gates["recovery_procedure_verified"] = {
            "status": "research_notes_present_hardware_unverified",
            "blocks_deployment": True,
        }
        gates["backup_requirements_met"] = {
            "status": "requirements_documented_not_collected",
            "blocks_deployment": True,
        }

    if webui_update_research_exists:
        gates["install_interface_verified"] = {
            "status": "stock_path_appears_full_package_only_webui_only_unofficial",
            "blocks_deployment": True,
        }

    if hardware_identity and hardware_identity.get("software_version") and hardware_identity.get("device_name"):
        # Only the primary Huawei offline-sample match can clear this gate.
        compatible = hardware_identity.get("compatible_with_offline_sample")
        adapter_ok = hardware_identity.get("compatible_with_adapter_baseline")
        if compatible is True:
            gates["hardware_identity_verified"] = {
                "status": "queried_read_only_matches_offline_sample",
                "blocks_deployment": False,
                "detail": hardware_identity,
            }
        elif adapter_ok is True and compatible is not True:
            gates["hardware_identity_verified"] = {
                "status": "live_revision_matched_but_offline_update_bin_unregistered",
                "blocks_deployment": True,
                "detail": hardware_identity,
            }
        elif compatible is False:
            gates["hardware_identity_verified"] = {
                "status": "queried_read_only_but_mismatched_offline_sample",
                "blocks_deployment": True,
                "detail": hardware_identity,
            }
        else:
            gates["hardware_identity_verified"] = {
                "status": "queried_read_only_secondary_adapter_or_incomplete",
                "blocks_deployment": True,
                "detail": hardware_identity,
            }

    if experiment is not None:
        marker = experiment / "NON-DEPLOYABLE"
        meta_path = experiment / "meta.json"
        if marker.is_file() or (meta_path.is_file() and not json.loads(meta_path.read_text()).get("deployable")):
            gates["explicit_operator_approval"] = {
                "status": "experiment_marked_non_deployable",
                "blocks_deployment": True,
            }
        dry = experiment / "container-dry-run" / "binary-comparison.json"
        if dry.is_file():
            gates["partition_crc_validated"] = {
                "status": "offline_splice_crc_checked_see_report",
                "blocks_deployment": gates["partition_crc_validated"]["blocks_deployment"],
                "report": str(dry),
            }

    blocking = [name for name, row in gates.items() if row["blocks_deployment"]]
    return {
        "schema_version": 2,
        "deployable": False,
        "blocked": True,
        "blocking_gates": blocking,
        "gates": gates,
        "verdict": "BLOCKED: compatibility, authenticity or recovery requirements are unverified",
        "requirements": {
            "installation": "authenticated package + verified install interface for this hardware",
            "backup": "original UPDATE.BIN digest, device identity, and any recoverable NV/export available offline",
            "recovery": "manufacturer or proven emergency path tested on matching hardware",
            "rollback": "known-good signed image ready before any write attempt",
        },
        "policy": [
            "This assessment never authorizes flashing.",
            "Passing offline CRC checks alone is insufficient for deployment.",
            "Cryptographic signature regeneration and hardware recovery must be solved first.",
        ],
    }


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def rollback_registry_path(workspace: Path) -> Path:
    return Path(workspace) / "rollback-registry.json"


def load_rollback_registry(workspace: Path) -> dict:
    path = rollback_registry_path(workspace)
    if not path.is_file():
        return {"schema_version": 1, "entries": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"schema_version": 1, "entries": [], "error": "registry_unreadable"}
    if not isinstance(data, dict):
        return {"schema_version": 1, "entries": []}
    entries = data.get("entries") or []
    if not isinstance(entries, list):
        entries = []
    return {"schema_version": int(data.get("schema_version") or 1), "entries": entries}


def register_rollback_image(
    workspace: Path,
    image_path: Path,
    *,
    target_version: str = "21.333.01.32.1226",
    expected_filename: str = "B310s-925_UPDATE_21.333.01.32.1226.BIN",
    offline_sample_sha256: str = KNOWN_OFFLINE_21_321_SHA256,
    device_id: str = "huawei-b310s-925-slt-21.333",
    product_name: str = "B310s-925",
    hardware_revision: str = "WL1B310CM01",
    hardware_family: str = "WL1B310CM",
    release_aliases: tuple[str, ...] = (
        "V200R001B333D01SP32C1226",
        "B310s-925_UPDATE_21.333.01.32.1226.BIN",
    ),
    source_note: str = "operator-supplied local free package",
) -> dict:
    """Verify and register a local UPDATE.BIN as the live rollback artifact.

    Never flashes. Rejects the known 21.321 research digest. Requires Balong
    parse + target version/product identity strings via acquire checks.
    """
    from routerlab.acquire import AcquireTarget, verify_candidate_file

    workspace = Path(workspace)
    workspace.mkdir(mode=0o700, parents=True, exist_ok=True)
    image_path = Path(image_path)
    if not image_path.is_file():
        raise FileNotFoundError(f"rollback image not found: {image_path}")

    sha = _sha256_file(image_path)
    size = image_path.stat().st_size
    if sha == offline_sample_sha256:
        return {
            "schema_version": 1,
            "registered": False,
            "path": str(image_path),
            "sha256": sha,
            "bytes": size,
            "reason": "refusing known 21.321 research sample — not a live 21.333 rollback image",
            "rollback_image_ready": False,
        }

    target = AcquireTarget(
        device_id=device_id,
        product_name=product_name,
        software_version=target_version,
        hardware_revision=hardware_revision,
        hardware_family=hardware_family,
        expected_filename=expected_filename,
        release_aliases=release_aliases,
    )
    verification = verify_candidate_file(image_path, target)
    if not verification.get("compatible"):
        return {
            "schema_version": 1,
            "registered": False,
            "path": str(image_path),
            "sha256": sha,
            "bytes": size,
            "verification": verification,
            "reason": "candidate failed Balong/identity verification for target version",
            "rollback_image_ready": False,
        }

    # Stage a private copy under firmware-acquire for durable rollback material.
    dest_dir = workspace / "firmware-acquire" / device_id / target_version
    dest_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    staged = dest_dir / expected_filename
    if staged.resolve() != image_path.resolve():
        staged.write_bytes(image_path.read_bytes())
        staged.chmod(0o600)

    entry = {
        "device_id": device_id,
        "software_version": target_version,
        "path": str(staged),
        "source_path": str(image_path),
        "bytes": staged.stat().st_size,
        "sha256": _sha256_file(staged),
        "expected_filename": expected_filename,
        "source_note": source_note,
        "verification": {
            "balong_parse_ok": verification.get("balong_parse_ok"),
            "all_header_crc_ok": verification.get("all_header_crc_ok"),
            "all_checksum_blocks_ok": verification.get("all_checksum_blocks_ok"),
            "version_string_match": verification.get("version_string_match"),
            "product_name_present": verification.get("product_name_present"),
            "hardware_family_present": verification.get("hardware_family_present"),
            "partition_count": verification.get("partition_count"),
        },
        "deployable": False,
        "authorizes_flash": False,
    }
    registry = load_rollback_registry(workspace)
    entries = [
        row
        for row in registry.get("entries", [])
        if not (
            row.get("device_id") == device_id
            and row.get("software_version") == target_version
        )
    ]
    entries.append(entry)
    payload = {
        "schema_version": 1,
        "entries": entries,
        "policy": [
            "Registry entry is offline authenticity material only.",
            "Registration never authorizes flashing or SIM unlock.",
        ],
    }
    reg_path = rollback_registry_path(workspace)
    reg_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    reg_path.chmod(0o600)

    readiness = assess_rollback_readiness(
        workspace,
        target_version=target_version,
        expected_filename=expected_filename,
        offline_sample_sha256=offline_sample_sha256,
    )
    return {
        "schema_version": 1,
        "registered": True,
        "registry_path": str(reg_path),
        "entry": entry,
        "rollback_image_ready": readiness.get("rollback_image_ready"),
        "readiness_verdict": readiness.get("verdict"),
        "policy": [
            "Registered for rollback readiness only — explicit approval still required before any write.",
        ],
    }


def assess_rollback_readiness(
    workspace: Path,
    *,
    target_version: str = "21.333.01.32.1226",
    expected_filename: str = "B310s-925_UPDATE_21.333.01.32.1226.BIN",
    offline_sample_sha256: str = KNOWN_OFFLINE_21_321_SHA256,
) -> dict:
    """Scan .local for a live-matching rollback image; reject known 21.321 traps."""
    workspace = Path(workspace)
    registry = load_rollback_registry(workspace)
    registered_by_sha = {
        str(row.get("sha256")): row
        for row in registry.get("entries", [])
        if row.get("sha256")
        and row.get("software_version") == target_version
        and row.get("sha256") != offline_sample_sha256
    }
    candidates: list[dict] = []
    search_roots = [
        workspace / "firmware-acquire",
        workspace / "backups",
        workspace,
    ]
    seen: set[Path] = set()
    for root in search_roots:
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            name = path.name
            lower = name.lower()
            if not (
                lower.endswith(".bin")
                or "update" in lower
                or name.startswith("NOT-21.333")
            ):
                continue
            resolved = path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            size = path.stat().st_size
            # Skip tiny non-images and huge accidental trees by requiring Balong-ish sizes.
            if size < 1_000_000 or size > 200_000_000:
                continue
            sha = _sha256_file(path)
            is_offline_trap = sha == offline_sample_sha256
            name_claims_target = target_version in name or expected_filename.lower() in lower
            reg = registered_by_sha.get(sha)
            acceptable = bool(reg) and not is_offline_trap
            if is_offline_trap:
                reason = "SHA-256 matches offline 21.321 research sample — not a 21.333 rollback image"
            elif acceptable:
                reason = "matches rollback-registry entry for target version"
            else:
                reason = "candidate present but not registered/authenticated as live 21.333 package"
            candidates.append({
                "path": str(path),
                "bytes": size,
                "sha256": sha,
                "name_claims_target_version": name_claims_target,
                "matches_known_21_321_sample": is_offline_trap,
                "acceptable_live_rollback": acceptable,
                "registry_path": reg.get("path") if reg else None,
                "reason": reason,
            })

    # Also surface registry entries whose files disappeared.
    for sha, reg in registered_by_sha.items():
        if any(row["sha256"] == sha for row in candidates):
            continue
        reg_file = Path(str(reg.get("path") or ""))
        if reg_file.is_file():
            candidates.append({
                "path": str(reg_file),
                "bytes": reg_file.stat().st_size,
                "sha256": sha,
                "name_claims_target_version": True,
                "matches_known_21_321_sample": False,
                "acceptable_live_rollback": True,
                "registry_path": str(reg_file),
                "reason": "matches rollback-registry entry for target version",
            })
        else:
            candidates.append({
                "path": str(reg.get("path")),
                "bytes": reg.get("bytes"),
                "sha256": sha,
                "name_claims_target_version": True,
                "matches_known_21_321_sample": False,
                "acceptable_live_rollback": False,
                "registry_path": str(reg.get("path")),
                "reason": "registered digest missing on disk — re-import with --register-rollback",
            })

    acceptable = [row for row in candidates if row["acceptable_live_rollback"]]
    traps = [row for row in candidates if row["matches_known_21_321_sample"]]
    ready = len(acceptable) > 0
    if ready:
        verdict = f"READY: {len(acceptable)} registered matching {target_version} rollback image(s)"
    elif traps:
        verdict = (
            "NOT READY: no authenticated matching 21.333 UPDATE.BIN; "
            f"found {len(traps)} 21.321 trap image(s)"
        )
    else:
        verdict = "NOT READY: no authenticated matching 21.333 UPDATE.BIN in .local/"
    return {
        "schema_version": 1,
        "target_version": target_version,
        "expected_filename": expected_filename,
        "known_offline_21_321_sha256": offline_sample_sha256,
        "registry_path": str(rollback_registry_path(workspace)),
        "registry_entries": len(registered_by_sha),
        "candidates": candidates,
        "trap_count": len(traps),
        "acceptable_count": len(acceptable),
        "rollback_image_ready": ready,
        "verdict": verdict,
        "policy": [
            "Never flash the 21.321 research sample onto the live 21.333 unit as rollback.",
            "Register a size+SHA-256 verified 21.333 package before any write path.",
            "This check never authorizes flashing.",
            "Use --register-rollback /path/to/UPDATE.BIN after obtaining a free matching package.",
        ],
    }


def _latest_nexa_stage_tarball(repo_root: Path) -> Path | None:
    dist = repo_root / "prototypes" / "nexa-router-os" / "dist"
    if not dist.is_dir():
        return None
    tarballs = sorted(dist.glob("nexa-router-os-*.tar.gz"))
    return tarballs[-1] if tarballs else None


def _inspect_nexa_stage_tarball(tarball: Path) -> dict:
    missing: list[str] = []
    present: list[str] = []
    try:
        with tarfile.open(tarball, "r:gz") as archive:
            names = set(archive.getnames())
    except (OSError, tarfile.TarError) as error:
        return {
            "ok": False,
            "path": str(tarball),
            "error": str(error),
            "missing": list(NEXA_STAGE_REQUIRED),
            "present": [],
        }
    for rel in NEXA_STAGE_REQUIRED:
        key = f"nexa/{rel}"
        if key in names:
            present.append(rel)
        else:
            missing.append(rel)
    return {
        "ok": not missing,
        "path": str(tarball),
        "bytes": tarball.stat().st_size,
        "sha256": _sha256_file(tarball),
        "missing": missing,
        "present": present,
    }


def _probe_tcp_ports(host: str, ports: tuple[int, ...]) -> dict[str, dict]:
    results: dict[str, dict] = {}
    for port in ports:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(1.0)
        try:
            code = sock.connect_ex((host, port))
            results[str(port)] = {"port": port, "open": code == 0}
        except OSError as error:
            results[str(port)] = {"port": port, "open": False, "error": str(error)}
        finally:
            sock.close()
    return results


def assess_nexa_on_device_preflight(
    repo_root: Path,
    workspace: Path,
    *,
    router_url: str | None = None,
) -> dict:
    """Aggregate gates for installing Nexa Router OS on the physical unit.

    Never flashes, never posts verify-simlock, never enables diagd. Reports what
    is ready for an authorized shell install versus what still blocks it.
    """
    repo_root = Path(repo_root)
    workspace = Path(workspace)
    rollback = assess_rollback_readiness(workspace)
    tarball = _latest_nexa_stage_tarball(repo_root)
    stage = (
        _inspect_nexa_stage_tarball(tarball)
        if tarball is not None
        else {"ok": False, "path": None, "missing": list(NEXA_STAGE_REQUIRED), "present": []}
    )

    backup_dirs = sorted((workspace / "backups").glob("readonly-*")) if (workspace / "backups").is_dir() else []
    backup_ready = False
    backup_detail: dict = {"present": False}
    if backup_dirs:
        latest = backup_dirs[-1]
        inventory = latest / "backup-inventory.json"
        backup_detail = {"present": True, "path": str(latest), "inventory": inventory.is_file()}
        backup_ready = inventory.is_file()

    approval_doc = repo_root / "docs" / "gated-execution-approval-b310s-925.md"
    approval = {
        "doc_present": approval_doc.is_file(),
        "path": str(approval_doc) if approval_doc.is_file() else None,
        "operator_signed": False,
        "note": "Requires explicit operator checklist initials before shell/NV/flash work",
    }

    shell = {
        "probed": False,
        "execution_channel_open": False,
        "ports": {},
        "verdict": "live router URL not provided — shell ports not probed this run",
    }
    sim = {
        "probed": False,
        "SimLockEnable": None,
        "SimLockRemainTimes": None,
        "ConnectionStatus": None,
        "verdict": "live router URL not provided",
    }
    storage = {
        "probed": False,
        "verdict": "live router URL not provided",
    }
    if router_url:
        from urllib.parse import urlparse

        from routerlab.live import HuaweiLiveSession

        host = urlparse(router_url).hostname or ""
        ports = _probe_tcp_ports(host, (22, 23, 80, 443, 8023, 5555, 8088))
        shell_open = any(
            ports.get(str(p), {}).get("open") for p in (22, 23, 8023, 5555)
        )
        shell = {
            "probed": True,
            "host": host,
            "ports": ports,
            "execution_channel_open": shell_open,
            "verdict": (
                "Shell-like port open — investigate before install"
                if shell_open
                else "No stock/gated shell port open (22/23/8023/5555); TFTP stage only after approved channel"
            ),
        }
        session = HuaweiLiveSession(router_url)
        simlock = session.get("/api/pin/simlock")
        pin = session.get("/api/pin/status")
        monitoring = session.get("/api/monitoring/status")
        plmn = session.get("/api/net/current-plmn")
        dataswitch = session.get("/api/dialup/mobile-dataswitch")
        info = session.get("/api/device/information")
        sim_data = (simlock.get("data") or {}) if simlock.get("ok") else {}
        pin_data = (pin.get("data") or {}) if pin.get("ok") else {}
        mon_data = (monitoring.get("data") or {}) if monitoring.get("ok") else {}
        plmn_data = (plmn.get("data") or {}) if plmn.get("ok") else {}
        ds_data = (dataswitch.get("data") or {}) if dataswitch.get("ok") else {}
        info_data = (info.get("data") or {}) if info.get("ok") else {}
        lock_on = str(sim_data.get("SimLockEnable") or sim_data.get("simlockenable") or "") == "1"
        sim = {
            "probed": True,
            "authenticated": session.authenticated,
            "SimLockEnable": sim_data.get("SimLockEnable") or sim_data.get("simlockenable"),
            "SimLockRemainTimes": sim_data.get("SimLockRemainTimes")
            or sim_data.get("simlockremaintimes"),
            "SimState": pin_data.get("SimState") or pin_data.get("simstate"),
            "ConnectionStatus": mon_data.get("ConnectionStatus"),
            "simlockStatus": mon_data.get("simlockStatus"),
            "CurrentNetworkType": mon_data.get("CurrentNetworkType"),
            "plmn_numeric": plmn_data.get("Numeric") or plmn_data.get("numeric"),
            "plmn_name": plmn_data.get("FullName") or plmn_data.get("fullname"),
            "mobile_dataswitch": ds_data.get("dataswitch") or ds_data.get("DataSwitch"),
            "imei_available": bool(info_data.get("Imei") or info_data.get("imei")),
            "imsi_available": bool(info_data.get("Imsi") or info_data.get("imsi")),
            "identity_note": (
                None
                if info.get("ok")
                else "IMEI/IMSI require --prompt-credentials (device/information auth-gated)"
            ),
            "rf_expectation": "TDD B38/B40 fixed-wireless SIMs after unlock; phone FDD SIMs are a poor match",
            "supported_paths": [
                "Insert SLT / SLT-authorized CPE SIM and re-run preflight / live-report",
                "Official SLT 1212 unlock code via stock WebUI only (never guess; remain times finite)",
            ],
            "verdict": (
                "Carrier SIM lock enabled — prefer SLT SIM or official unlock before multi-operator claims"
                if lock_on
                else "SimLockEnable not reported as 1 (confirm with authenticated live-report)"
            ),
            "policy": {"verify_simlock_called": False},
        }

        module = session.get("/api/global/module-switch")
        sdcard = session.get("/api/sdcard/sdcard")
        mod = (module.get("data") or {}) if module.get("ok") else {}
        sd = (sdcard.get("data") or {}) if sdcard.get("ok") else {}
        sd_status = str(sd.get("SDCardStatus") or sd.get("sdcardstatus") or "")
        sd_enabled = str(mod.get("sdcard_enabled") or "") == "1"
        samba_enabled = str(mod.get("sambashare_enabled") or "") == "1"
        storage = {
            "probed": True,
            "sdcard_enabled": mod.get("sdcard_enabled"),
            "sambashare_enabled": mod.get("sambashare_enabled"),
            "vpn_enabled": mod.get("vpn_enabled"),
            "SDCardStatus": sd_status,
            "SDShareMode": sd.get("SDShareMode") or sd.get("sdsharemode"),
            "sd_present": sd_status not in ("", "0"),
            "staging_candidate": (
                "Insert SD + approve enabling sdcard sharing, then stage package under /mnt/sdcard "
                "after shell — file upload APIs are present in WEBUI but inactive without media/module"
                if not sd_enabled or sd_status in ("", "0")
                else "SD present — after approved shell, prefer staging via /mnt/sdcard then nexa-install.sh"
            ),
            "notes": [
                "System autorun.sh is boot init only — not SD-card script execution",
                "PC Assistant update_autorun is HiLink host installer ISO, not custom app exec",
                "authconsole is a local password console (not LAN); wrong password lockout → reboot",
                "diag_switch/port_bridge are USB serial maintenance bridges, not LAN shells",
            ],
            "verdict": (
                "No SD media / sdcard module disabled — TFTP after shell remains preferred staging"
                if not sd_enabled or sd_status in ("", "0")
                else "SD path available as alternate staging once shell exists"
            ),
            "samba_enabled": samba_enabled,
        }

    blockers: list[str] = []
    if not stage.get("ok"):
        blockers.append("nexa_stage_tarball_incomplete")
    if not rollback.get("rollback_image_ready"):
        blockers.append("rollback_image_not_ready")
    if not backup_ready:
        blockers.append("backup_inventory_missing")
    if not approval["doc_present"]:
        blockers.append("approval_doc_missing")
    if router_url and not shell["execution_channel_open"]:
        blockers.append("no_execution_channel")
    if router_url and str(sim.get("SimLockEnable") or "") == "1":
        blockers.append("sim_lock_enabled")

    ready_for_shell_install = (
        bool(stage.get("ok"))
        and backup_ready
        and approval["doc_present"]
        and (shell["execution_channel_open"] if router_url else False)
    )

    return {
        "schema_version": 1,
        "mode": "read_only_preflight",
        "deployable": False,
        "on_device_install_authorized": False,
        "ready_for_shell_install": ready_for_shell_install,
        "blockers": blockers,
        "stage_package": stage,
        "rollback": {
            "rollback_image_ready": rollback.get("rollback_image_ready"),
            "acceptable_count": rollback.get("acceptable_count"),
            "trap_count": rollback.get("trap_count"),
            "verdict": rollback.get("verdict"),
            "target_version": rollback.get("target_version"),
        },
        "backup": backup_detail,
        "approval": approval,
        "execution_channel": shell,
        "sim_compatibility": sim,
        "storage_staging": storage,
        "next_actions": [
            "Keep stage tarball current: make -C prototypes/nexa-router-os host-scripts-check",
            "Obtain free matching 21.333 UPDATE.BIN then --register-rollback /path/to/BIN",
            "Refresh backup via --backup-inventory URL --prompt-credentials",
            "Resolve SIM via SLT-authorized SIM or official carrier unlock code only",
            "Sign docs/gated-execution-approval-b310s-925.md before enabling diagd shell",
            "After approved shell: tftp pull + sh nexa/scripts/nexa-install.sh",
        ],
        "policy": [
            "This preflight never authorizes flashing, NV writes, or SIM-unlock attempts.",
            "Nexa Router OS install still requires an approved execution channel on the device.",
            "Do not flash 21.321 research samples onto the live 21.333 unit.",
        ],
        "verdict": (
            "READY FOR SHELL INSTALL: stage+backup present and a shell port is open — still needs explicit approval"
            if ready_for_shell_install
            else "NOT READY FOR ON-DEVICE INSTALL: " + ", ".join(blockers)
        ),
    }
