# Privacy Policy for PyToNingans

**Effective Date:** December 6, 2026  
**Project Repository:** [pytoningans GitHub Repository](https://github.com/Meta-Dusk/pytoningans)

PyToNingans is an open-source desktop idler sandbox game and modding platform developed by MetaDusk. We respect your privacy and are committed to protecting any personal information you provide when using our services.

---

## 1. Information We Collect

PyToNingans is designed as an **offline-first application**. You do not need to provide any personal data or create an account to use the application or download local mods.

### Community Workshop Account (Optional)

If you choose to sign in using Google OAuth or create a community creator account to publish mods:

- **Account Information:** We receive your Google account email address, display name, and avatar image URL via standard Google OAuth 2.0 (`openid`, `email`, `profile` scopes).
- **Creator Profile:** We store your creator handle, published mods, and community mod ratings.

### Discord Rich Presence (Optional)

If you enable or use **Discord Rich Presence** while the Discord desktop client is running on your device:

- **Local IPC Activity Data:** PyToNingans communicates locally via Inter-Process Communication (IPC) with your Discord client to display your current in-app status (such as active session duration, simulation state, or loaded mod/entity details).
- **No Server Storage:** MetaDusk does **not** collect, log, or transmit your Discord account ID, username, friends list, or Rich Presence activity data to our servers or Supabase database.

We do **not** collect passwords (when signing in via Google OAuth), payment information, device identifiers, or tracking telemetry.

---

## 2. How We Use Your Information

Any information collected is used strictly to:

- Authenticate your identity as a verified mod author.
- Associate community mods, modpacks, releases, and reviews with your creator handle.
- Prevent duplicate accounts and abusive or spam community uploads.
- Display optional real-time activity status on your local Discord profile when Discord Rich Presence is enabled.

We do **not** sell, rent, trade, or share your personal information with third-party advertisers or data brokers.

---

## 3. Third-Party Services

We utilize or integrate with the following third-party services:

- **Google OAuth 2.0:** Handles user authentication for the Mod Workshop. Google's privacy policy can be viewed at [https://policies.google.com/privacy](https://policies.google.com/privacy).
- **Supabase:** Provides secure cloud database storage and authentication session tokens for published community mods. Supabase's privacy policy can be viewed at [https://supabase.com/privacy](https://supabase.com/privacy).
- **Discord (Rich Presence):** When enabled, sends local activity metadata to your running Discord desktop client so Discord can display your status according to your Discord privacy settings. Discord's privacy policy can be viewed at [https://discord.com/privacy](https://discord.com/privacy).

---

## 4. Data Retention and Deletion

Your profile information is retained for as long as your creator account remains active. You may request deletion of your account and associated published mods at any time by contacting us.

Because Discord Rich Presence operates locally between PyToNingans and your Discord client, no Rich Presence data is stored by MetaDusk, and you can stop sharing activity at any time by disabling Rich Presence in PyToNingans or turning off **Activity Privacy** in Discord.

---

## 5. Contact Information

If you have questions, concerns, or requests regarding this Privacy Policy, please open an issue on the [PyToNingans GitHub Repository](https://github.com/Meta-Dusk/pytoningans) or contact the project developer at:

- **Email:** [metadusk.dev@gmail.com](mailto:metadusk.dev@gmail.com)
- **GitHub:** <https://github.com/Meta-Dusk>
