# Pre-release live test

`python tools/live_test/run.py` runs before every release (before the version bump). It writes
`.pztest/live-report.json` and exits non-zero on any failure.
Options: `--skip-unit`, `--only-a` (stop after phase A while working on the harness), `--keep-server`.
A full run takes about 15 minutes.

What it does, in order:

1. **Unit tests** — every `tests/test_*.py` (skip with `--skip-unit`).
2. **Release package** — copies `mod/SlidingGates` the same way it is copied into the Workshop folder
   (`.pztest/package/SlidingGates`) and loads that copy, not the repo, on both the server and the client.
   `DoLuaChecksum=true`, so the client only joins when its files match the server's.
3. **Phase A** (harness mod `SGLiveTest`, server side `SGLT_Server.lua`):
   - core variants: 2/4/6 cells, chain-link and wood, N/W, forward/reverse, inner/outer, three qualities —
     build, closed collision, lock refusal, drive install/remove, open/close through the mod's client request,
     collision and client replication at rest, removal;
   - loaded-only polling: damage stage 1, chunk unload after a 600-tile teleport, no polling while unloaded,
     stage kept on reload, polling resumes, stage 2, a saved gate in a never-loaded chunk is never looked up;
   - persistence fixture: an open damaged gate, a locked outer gate, a gate with a drive and a battery.
4. **Restart** — RCON `save`, `quit`, container start on the same world.
5. **Phase B** — the fixture after the restart (registry instance, all parts, open state, collision, damage
   stage, lock still refusing, drive and battery, client sees the same state); then the player is demoted
   with RCON `setaccesslevel admin user` and opens/closes a gate through the real queued timed action, and a
   locked gate stays closed; the admin role is restored and the fixture removed.

## Setup (once)

- Server files in the Docker volume `pz-server-files`, same game version as the client:
  `docker run --rm -v pz-server-files:/data steamcmd/steamcmd:ubuntu-24 +force_install_dir /data +login anonymous +app_update 380870 validate +quit`
  (Build 42 is on the default public branch). Re-run it after each game update.
- `.pztest/server` is the server profile (world `sgintegration` with the `admin` character) and
  `.pztest/client` the client profile (`-cachedir`). Both are local and ignored by git.
- The client is `E:\SteamLibrary\steamapps\common\ProjectZomboid\ProjectZomboid64.exe`; close the game first.

## Notes

- After loading, the client waits on "Click to start"; the runner clicks the window centre through Win32
  calls. Screenshots of the game window are not readable, so all evidence comes from the logs.
- The harness logs in as `admin` and uses debug mode; the non-admin step only changes the role on the server.
- Not covered: two clients at once, zombie/vehicle damage, RF remote and battery charging, the build menu
  transaction, visual appearance. Check those by hand when a release touches them.
