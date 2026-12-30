Gekko 1.3.1: the newest update kit, and Restart now only closes Gekko once the update has started.

- **Restart now** starts the install first. Only once it has started does Gekko stop its jobs and close. If it can't start, Gekko shows why and keeps running, with its jobs and the downloaded update as they were; press Install in the status bar or Settings > About to try again. (Before, Gekko closed first and started the install on the way out, so a failure closed Gekko for nothing and the reason was only in the log.)
- **When I quit** still installs on the way out; if that fails, the reason goes in the log.
- Update kit 1.1 (app-standards): an update still downloading or waiting to be installed is never tidied away, and a release whose Windows file isn't up yet isn't offered.

To update from 1.3.0: press Update in Gekko.
