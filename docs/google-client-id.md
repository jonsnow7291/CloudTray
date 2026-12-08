# Creating your own Google OAuth client ID for rclone

rclone's shared Google client ID is rate-limited and being retired, so create your own. It is free and takes a few
minutes.

1. Open <https://console.cloud.google.com> and create a new project (for example `rclone`).
2. **APIs & Services → Library**: search for **Google Drive API** and enable it.
3. **Google Auth Platform → Audience** (older UI: *OAuth consent screen*):
   - User type: **External**.
   - Add your Google account under **Test users**.
   - Optionally publish the app ("In production"). In testing mode the refresh token expires after 7 days; published
     personal apps do not have that limit. Google will show an "unverified app" warning, which is expected for your own
     app.
4. **Credentials → Create credentials → OAuth client ID**, application type **Desktop app**. Copy the client ID and secret.
5. Run `rclone config`, create a remote of type `drive`, paste the client ID and secret, choose scope `1` (full
   access) and finish the browser login.

Notes:

- The client secret is stored in `~/.config/rclone/rclone.conf` in plain text. Do not share or commit that file. You can
  protect it with a password from `rclone config` → *Set configuration password*.
- If the browser says "Access blocked", your account is missing from the test users list.
- You can revoke access at <https://myaccount.google.com/permissions>.
