Gekko 1.3.0: Gekko updates itself, and Tether can update it from your phone.

**This is the last version you need to install by hand.** Download Gekko-v1.3.0-windows.zip and replace the App folder in E:\Pictures\Gekko with the one inside, as before. From now on, press Update.

- **Updates from inside Gekko:** it checks for a new version a few seconds after starting and twice a day. A new version shows as a chip in the status bar ("Update to X") and in Settings > About, where there's also Check for updates.
- **Update** shows the version, the download size and what's new, then downloads as a job in the queue: bar, percentage, MB done of MB total, speed, time elapsed and time left, and Stop.
- The download is checked (exact size, GitHub's SHA-256 fingerprint, every file unzips, and it says the right version). Then "Restart now" or "When I quit": Gekko closes properly, the new version goes in place of the App folder, and Gekko opens again with "Updated to X". If anything goes wrong, the old version is put back and Gekko tells you why the next time it opens. Settings, the library, playlists and the cache aren't touched.
- **Tether:** Gekko's App folder now has an app-info.json, so Tether finds Gekko, shows "Update: X" on its tile, and can update it from the phone.
- `Gekko.exe --quit` closes a running Gekko properly (running jobs stop, everything is saved) and never opens a window. Tether and the update use it.
- The release file is now named `Gekko-v1.3.0-windows.zip`, so the old `.../latest/download/Gekko.zip` link no longer works. The newest release is always at https://github.com/Sezekai/gekko/releases/latest
- Every build now tests a real update on Windows (an old copy downloads this release, swaps itself and restarts as the new version) and `--quit`, before anything is published.
