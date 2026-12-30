# Security

TrackCue runs inside the game and makes no network connections. It writes its files to `Documents/Assetto Corsa/TrackCueDelta`, and Custom Shaders Patch keeps its settings.
If you find a way to break any of that, or a problem in the release files, please report it privately:
open the [Security tab](https://github.com/magara08/trackcue-assetto-corsa/security/advisories/new) and choose **Report a vulnerability**.
Please do not open a public issue for it.

Only the latest release gets fixes. One person maintains this project in their free time, so an answer can take a couple of weeks.

Each release comes with `SHA256SUMS.txt`. To check a download in PowerShell, compare its line with the output of:

```powershell
Get-FileHash TrackCue-1.0.0.zip
```
