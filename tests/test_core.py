"""Automated unit tests for Echoes Manager core logic (runs against temp directories only)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import AppConfig
from core.coop_manager import parse_ip_addr_output, parse_ipconfig_output
from core.graphics_presets import (
    BLISS_PRESET_CONFIGS,
    SHADER_CHOICES,
    VERIFIED_KEYBINDS,
    apply_graphics_preset,
    apply_shader_choice,
    read_options_txt,
    restore_verified_keybinds,
    switch_resource_pack_base,
)
from core.java_manager import (
    apply_java_to_instance,
    auto_tune_jvm,
    get_java_download_url,
    recommend_heap_for_pack_mb,
)
from core.launcher import (
    detect_launchers,
    find_instances,
    get_system_ram_mb,
    read_instance_cfg,
    recommend_ram_mb,
    write_instance_cfg,
)
from core.mods_manager import (
    MOD_CATEGORIES,
    OPTIONAL_MODS,
    apply_mod_preset,
    scan_optional_mods,
    set_mod_enabled,
)
from core.sync_server import (
    SyncServer,
    diff_manifests,
    fetch_peer_manifest,
    format_connection_code,
    sync_manager_prefs_from_peer,
    sync_mod_states_from_peer,
)
from core.updater import fetch_latest_release, install_pack_from_zip, normalize_repo_slug


class EchoesCoreTests(unittest.TestCase):
    def test_config_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg = AppConfig(github_repo="TestUser/echoes-pack", ram_mb=10240, keep_options_txt=True)
            cfg.save(cfg_path)
            loaded = AppConfig.load(cfg_path)
            self.assertEqual(loaded.github_repo, "TestUser/echoes-pack")
            self.assertEqual(loaded.ram_mb, 10240)
            self.assertTrue(loaded.keep_options_txt)

    def test_ram_detection_and_recommendation(self) -> None:
        ram = get_system_ram_mb()
        self.assertGreaterEqual(ram, 2048)
        self.assertEqual(recommend_ram_mb(8192), 4096)
        self.assertEqual(recommend_ram_mb(16384), 8192)
        self.assertEqual(recommend_ram_mb(32768), 10240)

    def test_instance_cfg_strictly_inside_general(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "instance.cfg"
            cfg_path.write_text(
                "[General]\n"
                "InstanceType=OneSix\n"
                "name=ECHOES OF THE REALM\n"
                "MaxMemAlloc=4096\n"
                "\n"
                "[CustomSection]\n"
                "MaxMemAlloc=9999\n"
                "KeepMe=yes\n",
                encoding="utf-8",
            )
            write_instance_cfg(
                cfg_path,
                {
                    "MaxMemAlloc": 8192,
                    "OverrideMemory": True,
                    "NewKey": "hello",
                },
            )
            text = cfg_path.read_text(encoding="utf-8")
            general_vals = read_instance_cfg(cfg_path)
            self.assertEqual(general_vals["InstanceType"], "OneSix")
            self.assertEqual(general_vals["name"], "ECHOES OF THE REALM")
            self.assertEqual(general_vals["MaxMemAlloc"], "8192")
            self.assertEqual(general_vals["OverrideMemory"], "true")
            self.assertEqual(general_vals["NewKey"], "hello")
            # Ensure [CustomSection] was untouched
            self.assertIn("[CustomSection]\nMaxMemAlloc=9999\nKeepMe=yes", text)

    def test_launcher_and_instance_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "FreesmLauncher"
            inst = root / "instances" / "1.21.1-NeoForge-Echoes"
            (inst / ".minecraft").mkdir(parents=True)
            write_instance_cfg(inst / "instance.cfg", {"name": "ECHOES OF THE REALM"})

            other = root / "instances" / "Vanilla-1.20"
            (other / ".minecraft").mkdir(parents=True)
            write_instance_cfg(other / "instance.cfg", {"name": "Vanilla"})

            launchers = detect_launchers(extra_roots=[root])
            matching = [ln for ln in launchers if ln.root == root]
            self.assertEqual(len(matching), 1)
            instances = find_instances(matching[0])
            self.assertEqual(len(instances), 2)
            self.assertTrue(instances[0].is_recommended)
            self.assertEqual(instances[0].name, "ECHOES OF THE REALM")

    def test_java_apply_and_urls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inst = Path(tmp)
            apply_java_to_instance(
                inst,
                ram_mb=8192,
                java_path="/opt/java/bin/java",
                jvm_preset_key="java25_g1",
            )
            vals = read_instance_cfg(inst / "instance.cfg")
            self.assertEqual(vals["OverrideJavaLocation"], "true")
            self.assertEqual(vals["JavaPath"], "/opt/java/bin/java")
            self.assertEqual(vals["IgnoreJavaCompatibility"], "true")
            self.assertEqual(vals["OverrideJavaArgs"], "true")
            self.assertIn("UseCompactObjectHeaders", vals["JvmArgs"])
            self.assertEqual(vals["MinMemAlloc"], "8192")
            self.assertEqual(vals["MaxMemAlloc"], "8192")

        temurin_url, _ = get_java_download_url("temurin", 21)
        graal_url, _ = get_java_download_url("graalvm", 25)
        self.assertIn("api.adoptium.net", temurin_url)
        self.assertIn("download.oracle.com/graalvm/25", graal_url)

    def test_auto_tune_jvm_brackets(self) -> None:
        self.assertEqual(recommend_heap_for_pack_mb(8192), 4096)
        self.assertEqual(recommend_heap_for_pack_mb(12288), 6144)
        self.assertEqual(recommend_heap_for_pack_mb(16384), 8192)
        self.assertEqual(recommend_heap_for_pack_mb(24576), 10240)
        self.assertEqual(recommend_heap_for_pack_mb(32768), 12288)

        r25 = auto_tune_jvm(total_ram_mb=32768, cpu_cores=16, java_major=25)
        self.assertEqual(r25.ram_mb, 12288)
        self.assertEqual(r25.region_size, "16M")
        self.assertEqual(r25.jvm_preset_key, "java25_g1")
        self.assertIn("UseCompactObjectHeaders", r25.jvm_args)
        self.assertIn("UseStringDeduplication", r25.jvm_args)
        self.assertIn("G1HeapRegionSize=16M", r25.jvm_args)

        r21 = auto_tune_jvm(total_ram_mb=16384, cpu_cores=8, java_major=21)
        self.assertEqual(r21.ram_mb, 8192)
        self.assertEqual(r21.region_size, "8M")
        self.assertEqual(r21.jvm_preset_key, "java21_aikar")
        self.assertIn("G1HeapRegionSize=8M", r21.jvm_args)
        self.assertNotIn("UseCompactObjectHeaders", r21.jvm_args)

    def test_mods_scan_toggle_and_presets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mc_dir = Path(tmp) / ".minecraft"
            (mc_dir / "mods" / "Custom").mkdir(parents=True)
            (mc_dir / "mods" / "Utility").mkdir(parents=True)

            # Ensure Immersive-weathering is excluded to protect FTB Quests
            patterns = [spec.pattern.lower() for spec in OPTIONAL_MODS]
            self.assertGreaterEqual(len(OPTIONAL_MODS), 28)
            self.assertNotIn("immersive-weathering", patterns)
            self.assertEqual({spec.category for spec in OPTIONAL_MODS}, set(MOD_CATEGORIES))

            # Add JadeAddons alongside Jade to verify Jade doesn't match JadeAddons
            (mc_dir / "mods" / "Utility" / "JadeAddons-1.0.0.jar").write_bytes(b"jar")

            # Create mock jars for all optional mods
            for i, spec in enumerate(OPTIONAL_MODS):
                sub = "Custom" if i % 2 == 0 else "Utility"
                (mc_dir / "mods" / sub / f"{spec.pattern}-1.0.0.jar").write_bytes(b"jar")

            entries = scan_optional_mods(mc_dir)
            self.assertEqual(len(entries), len(OPTIONAL_MODS))
            self.assertTrue(all(e.installed and e.enabled for e in entries))
            jade_entry = next(e for e in entries if e.spec.pattern == "Jade")
            self.assertTrue(jade_entry.file_path is not None and "jadeaddons" not in jade_entry.file_path.name.lower())

            # Toggle single mod
            first = entries[0]
            assert first.file_path is not None
            disabled_path = set_mod_enabled(first.file_path, False)
            self.assertTrue(disabled_path.name.endswith(".jar.disabled"))
            reenabled_path = set_mod_enabled(disabled_path, True)
            self.assertTrue(reenabled_path.name.endswith(".jar"))

            # Preset: balanced disables grassiergrass, SnowRealMagic, sound-physics-remastered & balance-changing mods; RyoamicLights is ON
            apply_mod_preset(mc_dir, "balanced")
            states = {e.spec.pattern: e.enabled for e in scan_optional_mods(mc_dir)}
            self.assertFalse(states["grassiergrass"])
            self.assertTrue(states["RyoamicLights"])
            self.assertFalse(states["SnowRealMagic"])
            self.assertFalse(states["sound-physics-remastered"])
            self.assertFalse(states["FallingTree"])
            self.assertFalse(states["Simple-Vein-Miner"])
            self.assertTrue(states["shadesbro"])
            self.assertTrue(states["particlerain"])

            # Preset: max_fps disables 9 heavy/visual/sound mods + 16 extra optional + 2 balance-changing = 27
            apply_mod_preset(mc_dir, "max_fps")
            states = {e.spec.pattern: e.enabled for e in scan_optional_mods(mc_dir)}
            self.assertEqual(sum(1 for v in states.values() if not v), 27)
            self.assertFalse(states["FallingTree"])
            self.assertFalse(states["Simple-Vein-Miner"])
            self.assertFalse(states["holdmyitems"])
            self.assertFalse(states["hmi-mowzie-fix"])
            self.assertTrue(states["shadesbro"])

            # Preset: max_atmosphere enables all visual/QoL optional mods, keeps balance-changing mods OFF
            apply_mod_preset(mc_dir, "max_atmosphere")
            states = {e.spec.pattern: e.enabled for e in scan_optional_mods(mc_dir)}
            self.assertFalse(states["FallingTree"])
            self.assertFalse(states["Simple-Vein-Miner"])
            self.assertTrue(states["RyoamicLights"])
            self.assertTrue(states["grassiergrass"])

    def test_graphics_presets_shaders_rp_and_keybinds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mc_dir = Path(tmp) / ".minecraft"
            (mc_dir / "config" / "particlerain").mkdir(parents=True)
            (mc_dir / "shaderpacks").mkdir(parents=True)
            (mc_dir / "resourcepacks").mkdir(parents=True)
            (mc_dir / "resourcepacks" / "Whimscape.zip").write_bytes(b"zip")
            (mc_dir / "resourcepacks" / "Faithful 64x.zip").write_bytes(b"zip")
            (mc_dir / "resourcepacks" / "Better-Leaves.zip").write_bytes(b"zip")

            (mc_dir / "options.txt").write_text(
                'fov:0.5\nresourcePacks:["vanilla","file/Whimscape.zip","file/Default-Dark-Mode.zip","file/LowOnFire.zip"]\n',
                encoding="utf-8",
            )
            (mc_dir / "config" / "sodium-options.json").write_text(
                json.dumps({"quality": {"leaves_quality": "FANCY"}}), encoding="utf-8"
            )
            (mc_dir / "config" / "iris.properties").write_text(
                "enableShaders=false\nshaderPack=\n", encoding="utf-8"
            )
            (mc_dir / "shaderpacks" / "Mellow v3.5.1.zip.txt").write_text(
                "shadowMapResolution=1024\nCLOUDS_QUALITY=1\nUSER_CUSTOM_KEY=keep_me\n", encoding="utf-8"
            )
            (mc_dir / "shaderpacks" / "Bliss_v2.1.2_(Chocapic13_Shaders_edit).zip").write_bytes(b"zip")
            (mc_dir / "shaderpacks" / "Bliss_v2.1.2_(Chocapic13_Shaders_edit).zip.txt").write_text(
                "USER_BLISS_KEY=stay_here\nVOLUMETRIC_FOG=true\n", encoding="utf-8"
            )
            (mc_dir / "config" / "particlerain" / "config.json").write_text(
                json.dumps({"maxParticleAmount": 1000}), encoding="utf-8"
            )
            (mc_dir / "config" / "moreculling.toml").write_text(
                'leavesCullingMode = "DEFAULT"\n', encoding="utf-8"
            )

            touched = apply_graphics_preset(mc_dir, "balanced")
            self.assertIn("options.txt", touched)
            self.assertIn("config/sodium-options.json", touched)
            self.assertIn("config/iris.properties", touched)
            self.assertIn("shaderpacks/Mellow v3.5.1.zip.txt", touched)
            self.assertIn("shaderpacks/Bliss*.zip.txt", touched)

            # Verify shader configs merged minimal keys without wiping user-added keys
            mellow_txt = (mc_dir / "shaderpacks" / "Mellow v3.5.1.zip.txt").read_text(encoding="utf-8")
            self.assertIn("USER_CUSTOM_KEY=keep_me", mellow_txt)
            self.assertIn("shadowMapResolution=512", mellow_txt)

            bliss_txt = (mc_dir / "shaderpacks" / "Bliss_v2.1.2_(Chocapic13_Shaders_edit).zip.txt").read_text(encoding="utf-8")
            self.assertIn("USER_BLISS_KEY=stay_here", bliss_txt)
            for k, v in BLISS_PRESET_CONFIGS["ultra_fast"].items():
                self.assertIn(f"{k}={v}", bliss_txt)

            self.assertTrue(any("Bliss" in s for s, _ in SHADER_CHOICES))

            opts = read_options_txt(mc_dir / "options.txt")
            self.assertEqual(opts["renderDistance"], "10")
            self.assertTrue(30 <= int(opts["maxFps"]) <= 260)
            self.assertEqual(opts["fov"], "0.5")

            sodium = json.loads((mc_dir / "config" / "sodium-options.json").read_text(encoding="utf-8"))
            self.assertEqual(sodium["quality"]["leaves_quality"], "FAST")

            iris = (mc_dir / "config" / "iris.properties").read_text(encoding="utf-8")
            self.assertIn("enableShaders=true", iris)
            self.assertIn("shaderPack=Mellow v3.5.1.zip", iris)

            pr = json.loads((mc_dir / "config" / "particlerain" / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(pr["maxParticleAmount"], 550)

            # Switch shader OFF
            apply_shader_choice(mc_dir, "")
            self.assertIn("enableShaders=false", (mc_dir / "config" / "iris.properties").read_text(encoding="utf-8"))

            # Switch RP base keeping overlays
            switch_resource_pack_base(mc_dir, "faithful")
            rps = json.loads(read_options_txt(mc_dir / "options.txt")["resourcePacks"])
            self.assertIn("file/Faithful 64x.zip", rps)
            self.assertNotIn("file/Whimscape.zip", rps)
            self.assertIn("file/Default-Dark-Mode.zip", rps)
            self.assertIn("file/LowOnFire.zip", rps)

            # Restore keybinds
            count = restore_verified_keybinds(mc_dir)
            self.assertEqual(count, len(VERIFIED_KEYBINDS))
            opts_after = read_options_txt(mc_dir / "options.txt")
            self.assertEqual(opts_after["key_key.ftbquests.quests"], "key.keyboard.g")
            self.assertEqual(opts_after["key_key.trade_cycling.cycle_trades"], "key.keyboard.keypad.6")

    def test_safe_zip_extraction_preserves_saves_and_maps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inst = Path(tmp) / "instance"
            mc_dir = inst / ".minecraft"
            (mc_dir / "saves" / "MyWorld").mkdir(parents=True)
            (mc_dir / "saves" / "MyWorld" / "level.dat").write_text("KEEP_SAVE", encoding="utf-8")
            (mc_dir / "xaero" / "waypoints").mkdir(parents=True)
            (mc_dir / "xaero" / "waypoints" / "wp.txt").write_text("KEEP_WP", encoding="utf-8")
            (mc_dir / "options.txt").write_text("fov:0.9\n", encoding="utf-8")

            zip_path = Path(tmp) / "pack.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("EchoesPack/.minecraft/mods/testmod.jar", "NEW_MOD")
                zf.writestr("EchoesPack/.minecraft/config/test.toml", "ok = true")
                zf.writestr("EchoesPack/.minecraft/saves/MyWorld/level.dat", "OVERWRITE_BAD")
                zf.writestr("EchoesPack/.minecraft/screenshots/s1.png", "BAD_SHOT")
                zf.writestr("EchoesPack/.minecraft/xaero/waypoints/wp.txt", "BAD_WP")
                zf.writestr("EchoesPack/.minecraft/journeymap/data.json", "BAD_JM")
                zf.writestr("EchoesPack/.minecraft/options.txt", "fov:0.1\n")

            stats = install_pack_from_zip(zip_path, inst, keep_options_txt=True)
            self.assertEqual(stats["extracted"], 2)
            self.assertEqual(stats["skipped_protected"], 4)
            self.assertEqual(stats["skipped_options"], 1)
            self.assertEqual((mc_dir / "saves" / "MyWorld" / "level.dat").read_text(encoding="utf-8"), "KEEP_SAVE")
            self.assertEqual((mc_dir / "xaero" / "waypoints" / "wp.txt").read_text(encoding="utf-8"), "KEEP_WP")
            opts_after = (mc_dir / "options.txt").read_text(encoding="utf-8")
            self.assertIn("fov:0.9", opts_after)
            self.assertTrue((mc_dir / "mods" / "testmod.jar").exists())
            self.assertFalse((mc_dir / "screenshots" / "s1.png").exists())
            self.assertFalse((mc_dir / "journeymap" / "data.json").exists())

    def test_repo_slug_and_github_release_mock(self) -> None:
        self.assertEqual(normalize_repo_slug("https://github.com/Alex/echoes-of-the-realm.git"), "Alex/echoes-of-the-realm")
        self.assertEqual(normalize_repo_slug("Alex/echoes-of-the-realm"), "Alex/echoes-of-the-realm")

        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.json.return_value = {
            "tag_name": "v1.4.2",
            "name": "Echoes v1.4.2",
            "body": "Фиксы и оптимизация.",
            "published_at": "2026-12-01T12:00:00Z",
            "assets": [
                {
                    "name": "Echoes-Server-1.4.2.zip",
                    "browser_download_url": "https://example.com/server.zip",
                    "size": 1000,
                },
                {
                    "name": "Echoes-Of-The-Realm-1.4.2.zip",
                    "browser_download_url": "https://example.com/client.zip",
                    "size": 250000000,
                },
            ],
        }
        with patch("core.updater.requests.get", return_value=fake_resp):
            rel = fetch_latest_release("Alex/echoes-of-the-realm")
            self.assertEqual(rel.tag, "v1.4.2")
            self.assertEqual(rel.asset_name, "Echoes-Of-The-Realm-1.4.2.zip")
            self.assertEqual(rel.download_url, "https://example.com/client.zip")

    def test_zerotier_and_vpn_parsers(self) -> None:
        linux_sample = (
            "1: lo: <LOOPBACK,UP> mtu 65536\n"
            "    inet 127.0.0.1/8 scope host lo\n"
            "4: zt6ov2abc1: <BROADCAST,MULTICAST,UP> mtu 2800\n"
            "    inet 10.16.115.95/24 brd 10.16.115.255 scope global zt6ov2abc1\n"
            "5: happ-xray: <POINTOPOINT,MULTICAST,NOARP,UP> mtu 1500\n"
            "    inet 172.19.0.1/30 scope global happ-xray\n"
            "6: wg0: <POINTOPOINT,NOARP,UP> mtu 1420\n"
        )
        zt_ifaces, zt_ips, vpn_ifaces = parse_ip_addr_output(linux_sample)
        self.assertEqual(zt_ifaces, ["zt6ov2abc1"])
        self.assertEqual(zt_ips, ["10.16.115.95"])
        self.assertEqual(vpn_ifaces, ["happ-xray", "wg0"])

        win_sample = (
            "Ethernet adapter ZeroTier One [abc123]:\n"
            "   IPv4 Address. . . . . . . . . . . : 10.16.115.42\n"
            "Unknown adapter WireGuard Tunnel:\n"
            "   IPv4 Address. . . . . . . . . . . : 10.8.0.2\n"
        )
        w_zt, w_ips, w_vpns = parse_ipconfig_output(win_sample)
        self.assertEqual(w_zt, ["Ethernet adapter ZeroTier One [abc123]"])
        self.assertEqual(w_ips, ["10.16.115.42"])
        self.assertEqual(w_vpns, ["Unknown adapter WireGuard Tunnel"])

    def test_sync_server_loopback_diff_auth_and_sync(self) -> None:
        peer_manifest = {
            "pack_version": "v1.5.0",
            "mods_enabled": ["Custom/shared_a.jar", "Custom/only_peer.jar"],
            "mods_disabled": ["Custom/shared_b.jar.disabled"],
            "active_shader": "Mellow v3.5.1.zip",
            "active_resource_packs": ["vanilla", "file/Whimscape.zip"],
            "manager_prefs": {
                "github_repo": "Peer/echoes-pack",
                "selected_jvm_preset": "java21_aikar",
                "keep_options_txt": True,
            },
        }
        server = SyncServer(lambda: peer_manifest, host="127.0.0.1", port=0, token="A7K2M9")
        port = server.start()
        try:
            good_code = format_connection_code("127.0.0.1", port, "A7K2M9")
            bad_code = format_connection_code("127.0.0.1", port, "WRONGT")

            # Auth rejection (403)
            with self.assertRaises(PermissionError):
                fetch_peer_manifest(bad_code)

            # Successful manifest fetch
            fetched = fetch_peer_manifest(good_code)
            self.assertEqual(fetched["pack_version"], "v1.5.0")

            local_manifest = {
                "pack_version": "v1.4.0",
                "mods_enabled": ["Custom/shared_b.jar", "Custom/only_local.jar"],
                "mods_disabled": ["Custom/shared_a.jar.disabled"],
                "active_shader": "",
                "active_resource_packs": ["vanilla"],
                "manager_prefs": {
                    "github_repo": "Me/echoes-pack",
                    "selected_jvm_preset": "java25_g1",
                    "keep_options_txt": False,
                },
            }
            diff = diff_manifests(local_manifest, fetched)
            self.assertEqual(diff.only_on_peer, ["Custom/only_peer.jar"])
            self.assertEqual(diff.only_on_local, ["Custom/only_local.jar"])
            self.assertEqual(
                diff.state_mismatches,
                [
                    ("Custom/shared_a.jar", False, True),
                    ("Custom/shared_b.jar", True, False),
                ],
            )
            self.assertTrue(len(diff.other_diffs) >= 2)

            # Verify mod state toggle sync against temp directory
            with tempfile.TemporaryDirectory() as tmp:
                mc_dir = Path(tmp) / ".minecraft"
                (mc_dir / "mods" / "Custom").mkdir(parents=True)
                (mc_dir / "mods" / "Custom" / "shared_a.jar.disabled").write_bytes(b"a")
                (mc_dir / "mods" / "Custom" / "shared_b.jar").write_bytes(b"b")
                changed = sync_mod_states_from_peer(mc_dir, diff)
                self.assertEqual(changed, 2)
                self.assertTrue((mc_dir / "mods" / "Custom" / "shared_a.jar").exists())
                self.assertTrue((mc_dir / "mods" / "Custom" / "shared_b.jar.disabled").exists())

                # Verify safe manager prefs sync preserves launcher/instance/ram/java
                cfg = AppConfig(
                    launcher_root="/keep/launcher",
                    instance_path="/keep/instance",
                    ram_mb=12288,
                    selected_java_path="/keep/java",
                )
                with patch.object(AppConfig, "save", return_value=Path(tmp) / "config.json"):
                    updated = sync_manager_prefs_from_peer(cfg, fetched)
                self.assertEqual(set(updated), {"github_repo", "selected_jvm_preset", "keep_options_txt"})
                self.assertEqual(cfg.github_repo, "Peer/echoes-pack")
                self.assertEqual(cfg.selected_jvm_preset, "java21_aikar")
                self.assertTrue(cfg.keep_options_txt)
                self.assertEqual(cfg.launcher_root, "/keep/launcher")
                self.assertEqual(cfg.instance_path, "/keep/instance")
                self.assertEqual(cfg.ram_mb, 12288)
                self.assertEqual(cfg.selected_java_path, "/keep/java")
        finally:
            server.stop()

    def test_resolve_target_folder_and_safe_redirect(self) -> None:
        from core.launcher import DEFAULT_INSTANCE_NAME, resolve_target_folder

        with tempfile.TemporaryDirectory() as tmp:
            launcher = Path(tmp) / "FreesmLauncher"
            instances = launcher / "instances"
            instances.mkdir(parents=True)

            # 1. Selecting launcher root redirects to instances/Echoes of the Realm
            lr, target = resolve_target_folder(launcher)
            self.assertEqual(lr, launcher)
            self.assertEqual(target, instances / DEFAULT_INSTANCE_NAME)

            # 2. Selecting instances/ dir redirects to instances/Echoes of the Realm
            lr2, target2 = resolve_target_folder(instances)
            self.assertEqual(lr2, launcher)
            self.assertEqual(target2, instances / DEFAULT_INSTANCE_NAME)

            # 3. install_pack_from_zip refuses to dump loose files directly into instances/
            zip_path = Path(tmp) / "pack.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("instance.cfg", "[General]\nname=Echoes\n")
                zf.writestr("mmc-pack.json", "{}")
                zf.writestr(".minecraft/mods/test.jar", b"jar")
            install_pack_from_zip(zip_path, instances)
            self.assertFalse((instances / "instance.cfg").exists())
            self.assertFalse((instances / ".minecraft").exists())
            expected = instances / DEFAULT_INSTANCE_NAME
            self.assertTrue((expected / "instance.cfg").exists())
            self.assertTrue((expected / "mmc-pack.json").exists())
            self.assertTrue((expected / ".minecraft" / "mods" / "test.jar").exists())

    def test_install_sanitizes_java25_flag_and_missing_javapath(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inst = Path(tmp) / "Echoes"
            zip_path = Path(tmp) / "pack.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr(
                    "instance.cfg",
                    "[General]\n"
                    "name=Echoes\n"
                    "JavaPath=/nonexistent/linux/graalvm-25/bin/java\n"
                    'JvmArgs="-XX:+UseG1GC -XX:+UseCompactObjectHeaders -XX:MaxGCPauseMillis=50"\n',
                )
            install_pack_from_zip(zip_path, inst)
            cfg = read_instance_cfg(inst / "instance.cfg")
            self.assertEqual(cfg["JavaPath"], "")
            self.assertNotIn("UseCompactObjectHeaders", cfg["JvmArgs"])
            self.assertIn("-XX:+UseG1GC", cfg["JvmArgs"])

    def test_apply_monitor_fps_cap(self) -> None:
        from core.graphics_presets import apply_monitor_fps_cap, read_options_txt

        with tempfile.TemporaryDirectory() as tmp:
            mc_dir = Path(tmp) / ".minecraft"
            mc_dir.mkdir(parents=True)
            (mc_dir / "options.txt").write_text("fov:0.875\nmaxFps:120\n", encoding="utf-8")
            hz, applied = apply_monitor_fps_cap(mc_dir, offset=50, hz_override=144)
            self.assertEqual((hz, applied), (144, 194))
            opts = read_options_txt(mc_dir / "options.txt")
            self.assertEqual(opts["maxFps"], "194")
            self.assertEqual(opts["fov"], "0.875")

    def test_self_update_version_and_asset_selection(self) -> None:
        from core.self_update import _select_platform_asset, is_newer_version

        self.assertTrue(is_newer_version("1.0.0", "v1.0.1"))
        self.assertTrue(is_newer_version("v1.0.9", "v1.1.0"))
        self.assertFalse(is_newer_version("1.0.0", "v1.0.0"))
        self.assertFalse(is_newer_version("1.2.0", "v1.1.9"))

        assets = [
            {"name": "EchoesManager", "browser_download_url": "https://example.com/linux", "size": 100},
            {"name": "EchoesManager.exe", "browser_download_url": "https://example.com/win.exe", "size": 200},
            {"name": "checksums.sha256", "browser_download_url": "https://example.com/sha", "size": 10},
        ]
        self.assertEqual(_select_platform_asset(assets, target_platform="win32")["name"], "EchoesManager.exe")
        self.assertEqual(_select_platform_asset(assets, target_platform="linux")["name"], "EchoesManager")

    def test_manifest_diff_respects_disabled_and_protected(self) -> None:
        from core.manifest_updater import (
            ManifestFile,
            ManifestInfo,
            _save_tracked_paths,
            compute_sha1,
            diff_manifest_against_instance,
        )

        with tempfile.TemporaryDirectory() as tmp:
            inst = Path(tmp) / "Echoes"
            mods = inst / ".minecraft" / "mods" / "Custom"
            saves = inst / ".minecraft" / "saves" / "World"
            mods.mkdir(parents=True)
            saves.mkdir(parents=True)
            (saves / "level.dat").write_bytes(b"world")

            same_mod = mods / "opt.jar.disabled"
            same_mod.write_bytes(b"same-content")
            same_sha = compute_sha1(same_mod)

            old_mod = mods / "removed_from_pack.jar"
            old_mod.write_bytes(b"old")

            user_mod = mods / "friends_own_mod.jar"
            user_mod.write_bytes(b"keep-me")

            # Simulate previous manifest tracking ONLY opt.jar and removed_from_pack.jar
            _save_tracked_paths(
                inst,
                {
                    ".minecraft/mods/Custom/opt.jar",
                    ".minecraft/mods/Custom/removed_from_pack.jar",
                },
            )

            manifest = ManifestInfo(
                version="v1.2.0",
                pack_name="Echoes",
                repo="qewea11/echoes-of-the-realm",
                branch="main",
                generated_at="2026-12-25T00:00:00Z",
                managed_roots=[".minecraft/mods"],
                files=[
                    ManifestFile(".minecraft/mods/Custom/opt.jar", same_sha, 12, "modrinth", "https://cdn/opt.jar"),
                    ManifestFile(".minecraft/mods/Custom/new.jar", "deadbeef", 20, "github", "https://raw/new.jar"),
                    ManifestFile(".minecraft/saves/World/level.dat", "0000", 5, "github", "https://raw/bad"),
                ],
            )
            plan = diff_manifest_against_instance(manifest, inst)
            # opt.jar matches opt.jar.disabled by SHA-1 -> unchanged
            self.assertEqual(plan.unchanged, 1)
            self.assertEqual(plan.skipped_protected, 1)
            self.assertEqual([f.path for f in plan.to_download], [".minecraft/mods/Custom/new.jar"])
            # ONLY removed_from_pack.jar is deleted; friends_own_mod.jar is NEVER touched!
            self.assertEqual([p.name for p in plan.to_remove], ["removed_from_pack.jar"])

    def test_cp866_decode_hmi_sync_and_render_distances(self) -> None:
        from core.coop_manager import _decode_cmd_output
        from core.graphics_presets import GRAPHICS_PRESETS, SHADER_CHOICES
        from core.mods_manager import sync_hmi_mowzie_fix

        # Render distances: low=8, balanced=10, pretty=12, ultra=14
        rd = {p.key: p.options["renderDistance"] for p in GRAPHICS_PRESETS}
        self.assertEqual(rd, {"low": "8", "balanced": "10", "pretty": "12", "ultra": "14"})

        # Bliss included, Complementary removed
        shader_vals = [v for v, _ in SHADER_CHOICES]
        self.assertTrue(any("bliss" in v.lower() for v in shader_vals))
        self.assertFalse(any("complementary" in v.lower() for v in shader_vals))

        # Cyrillic cp866 decoding
        with patch("sys.platform", "win32"):
            raw = "Неизвестный адаптер happ-xray:".encode("cp866")
            self.assertEqual(_decode_cmd_output(raw), "Неизвестный адаптер happ-xray:")

        # HMI + Mowzie's Mobs Fix auto-sync
        with tempfile.TemporaryDirectory() as tmp:
            mc_dir = Path(tmp) / ".minecraft"
            (mc_dir / "mods" / "Utility").mkdir(parents=True)
            (mc_dir / "mods" / "Mobs").mkdir(parents=True)
            (mc_dir / "mods" / "Mobs" / "mowziesmobs-1.7.jar").write_bytes(b"m")
            (mc_dir / "mods" / "Utility" / "holdmyitems-6.0.1.jar").write_bytes(b"h")
            (mc_dir / "mods" / "Utility" / "hmi-mowzie-fix-1.0.0.jar.disabled").write_bytes(b"f")

            changed, _ = sync_hmi_mowzie_fix(mc_dir)
            self.assertTrue(changed)
            self.assertTrue((mc_dir / "mods" / "Utility" / "hmi-mowzie-fix-1.0.0.jar").is_file())

            # Turning HMI off disables the fix automatically
            (mc_dir / "mods" / "Utility" / "holdmyitems-6.0.1.jar").rename(
                mc_dir / "mods" / "Utility" / "holdmyitems-6.0.1.jar.disabled"
            )
            changed2, _ = sync_hmi_mowzie_fix(mc_dir)
            self.assertTrue(changed2)
            self.assertTrue((mc_dir / "mods" / "Utility" / "hmi-mowzie-fix-1.0.0.jar.disabled").is_file())

    def test_optional_installer_user_tracking_and_deps(self) -> None:
        from core.optional_installer import (
            OptionalAssetFile,
            OptionalCatalogItem,
            download_optional_item,
            remove_optional_item,
        )

        with tempfile.TemporaryDirectory() as tmp:
            inst = Path(tmp) / "Echoes"
            inst.mkdir(parents=True)
            item = OptionalCatalogItem(
                key="blur-neoforge",
                title="Blur+",
                kind="mod",
                file=OptionalAssetFile(".minecraft/mods/Utility/blur-neoforge.jar", "", 3, "modrinth", "http://x/b"),
                deps=[OptionalAssetFile(".minecraft/mods/Library/midnightlib.jar", "", 3, "modrinth", "http://x/m")],
            )

            def fake_dl(url, dest):
                dest.write_bytes(b"jar")
                return dest

            with patch("core.optional_installer.download_file", side_effect=fake_dl):
                res = download_optional_item(inst, item)
            self.assertEqual(res, {"files": 1, "deps": 1})
            self.assertTrue((inst / ".minecraft" / "mods" / "Utility" / "blur-neoforge.jar").is_file())
            self.assertTrue((inst / ".minecraft" / "mods" / "Library" / "midnightlib.jar").is_file())

            # Cannot remove unknown / non-button-downloaded mod
            with self.assertRaises(ValueError):
                remove_optional_item(inst, "some-other-mod")

            # Removing blur-neoforge removes its unused midnightlib dep too
            rm = remove_optional_item(inst, "blur-neoforge")
            self.assertEqual(rm, {"files": 1, "deps": 1})
            self.assertFalse((inst / ".minecraft" / "mods" / "Utility" / "blur-neoforge.jar").exists())
            self.assertFalse((inst / ".minecraft" / "mods" / "Library" / "midnightlib.jar").exists())

    def test_manifest_mod_version_upgrade_and_dedup(self) -> None:
        from core.manifest_updater import ManifestFile, ManifestInfo, _mod_stem, compute_sha1, diff_manifest_against_instance

        self.assertEqual(_mod_stem("jei-1.21.1-neoforge-19.21.0.jar"), "jei")
        self.assertEqual(_mod_stem("jei-1.21.1-neoforge-19.22.0.jar"), "jei")
        self.assertEqual(_mod_stem("shadesbro-1.0.0.jar.disabled"), "shadesbro")

        with tempfile.TemporaryDirectory() as tmp:
            inst = Path(tmp) / "Echoes"
            mods = inst / ".minecraft" / "mods" / "Utility"
            mods.mkdir(parents=True)

            # Old version of JEI should be replaced when manifest has newer version
            old_jei = mods / "jei-1.21.1-neoforge-19.21.0.jar"
            old_jei.write_bytes(b"old-jei")

            # Renamed identical file should NOT be re-downloaded
            same_file = mods / "renamed_mod-1.0.jar"
            same_file.write_bytes(b"identical-bytes")
            same_sha = compute_sha1(same_file)

            manifest = ManifestInfo(
                version="v1.3.0",
                pack_name="Echoes",
                repo="qewea11/echoes-of-the-realm",
                branch="main",
                generated_at="2026-12-27T00:00:00Z",
                managed_roots=[".minecraft/mods"],
                files=[
                    ManifestFile(".minecraft/mods/Utility/jei-1.21.1-neoforge-19.22.0.jar", "newhash", 10, "modrinth", "http://x/j"),
                    ManifestFile(".minecraft/mods/Utility/other_name-1.0.jar", same_sha, 15, "modrinth", "http://x/s"),
                ],
            )
            plan = diff_manifest_against_instance(manifest, inst)
            self.assertEqual(plan.unchanged, 1)
            self.assertEqual([f.path for f in plan.to_download], [".minecraft/mods/Utility/jei-1.21.1-neoforge-19.22.0.jar"])
            self.assertEqual([p.name for p in plan.to_remove], ["jei-1.21.1-neoforge-19.21.0.jar"])

    def test_scan_windows_drives_finds_nested_launcher(self) -> None:
        from core.launcher import _scan_windows_drives_for_launchers

        with tempfile.TemporaryDirectory() as tmp:
            nested = Path(tmp) / "Antigraviti papka" / "Minetcraft" / "FreesmLauncher"
            (nested / "instances" / "Echoes").mkdir(parents=True)
            found = _scan_windows_drives_for_launchers([Path(tmp)], max_depth=3, time_budget_sec=2.0)
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0][0], "Freesm Launcher")
            self.assertEqual(found[0][1], nested)

    def test_detect_matching_mod_preset(self) -> None:
        from core.mods_manager import detect_matching_mod_preset

        with tempfile.TemporaryDirectory() as tmp:
            mc_dir = Path(tmp) / ".minecraft"
            (mc_dir / "mods" / "Custom").mkdir(parents=True)
            for spec in OPTIONAL_MODS:
                (mc_dir / "mods" / "Custom" / f"{spec.pattern}-1.0.0.jar").write_bytes(b"j")

            apply_mod_preset(mc_dir, "balanced")
            self.assertEqual(detect_matching_mod_preset(scan_optional_mods(mc_dir)), "balanced")

            # Toggle one mod off -> Custom preset (None)
            entries = scan_optional_mods(mc_dir)
            shades = next(e for e in entries if e.spec.pattern == "shadesbro")
            assert shades.file_path is not None
            set_mod_enabled(shades.file_path, False)
            self.assertIsNone(detect_matching_mod_preset(scan_optional_mods(mc_dir)))

            # Toggle it back on -> automatically returns to "balanced"
            entries2 = scan_optional_mods(mc_dir)
            shades2 = next(e for e in entries2 if e.spec.pattern == "shadesbro")
            assert shades2.file_path is not None
            set_mod_enabled(shades2.file_path, True)
            self.assertEqual(detect_matching_mod_preset(scan_optional_mods(mc_dir)), "balanced")


if __name__ == "__main__":
    unittest.main()
