# DRISHTI portal version history

The first frontend revision on the first-parent history of `command-center` is v1.0.0. Each subsequent revision touching `frontend_member_1/command-center` increments the patch number. These retrospective numbers identify source revisions. They do not imply every commit was deployed.

## v1.0.50 and later

Starting with v1.0.50 the shared footer shows the portal version, Git revision and update time in IST. The **Check for updates** button compares the current tab with the same site's `/version.json`. It never refreshes a working session without a click. Compare the linked commit with GitHub to check for changes awaiting deployment.

The deployment branches share v1.0.49 as their baseline. Subsequent patch numbers are calculated independently on each branch. Identical version numbers on different branches can represent different commits. Build from a complete Git checkout for sequential numbering. A history-limited build uses the package version with a source identifier when available. If the frontend commit time is unavailable, the footer labels the build time explicitly.

## Earlier frontend revisions

| Version | Updated (IST) | Commit | Change |
| --- | --- | --- | --- |
| v1.0.49 | 01 Jan 2027, 11:40 | [b0dabb0](https://github.com/aryxan/DRISHTI/commit/b0dabb0ddd799053d3cdc5366c9a9b14bcc853d0) | Unify login verification with animated authenticator and email challenges |
| v1.0.48 | 01 Jan 2027, 03:04 | [42e0d66](https://github.com/aryxan/DRISHTI/commit/42e0d66019698dc4b113dad1198125761c6bbf7d) | Unify loading screens across DRISHTI portals with accessible progress and a custom skyline |
| v1.0.47 | 01 Jan 2027, 02:56 | [fe4145e](https://github.com/aryxan/DRISHTI/commit/fe4145e395f7472c4858972d557aae46df66b099) | Align portal APIs, enforce complaint limits and safeguard drafts and email delivery |
| v1.0.46 | 01 Jan 2027, 02:45 | [0bacb4d](https://github.com/aryxan/DRISHTI/commit/0bacb4da668843d0103be128d1182f4d619aa262) | Simplify the multi-portal chooser with a neutral, accessible list and dark mode |
| v1.0.45 | 01 Jan 2027, 02:41 | [600744b](https://github.com/aryxan/DRISHTI/commit/600744b8a69e2de282315fa1ec8dd2a90398a70c) | Track complaints across portals and email filers on registration and status changes |
| v1.0.44 | 01 Jan 2027, 01:56 | [80f27c0](https://github.com/aryxan/DRISHTI/commit/80f27c02c24dc15075ee30922c3d8562adb0ff52) | Redesign Security Auditor with account inspection, paged event search and runtime monitoring |
| v1.0.43 | 31 Dec 2026, 21:32 | [0151058](https://github.com/aryxan/DRISHTI/commit/015105896f9dc67622e5721bb6a8dc91bfd142bf) | Show authenticator enrollment in the Security Auditor user directory |
| v1.0.42 | 31 Dec 2026, 21:22 | [8a454a0](https://github.com/aryxan/DRISHTI/commit/8a454a0924ec967bfc535c2a9700431349b1c657) | Use the portal catalog for credentials and accept AI access on create and edit |
| v1.0.41 | 31 Dec 2026, 21:20 | [0abf74d](https://github.com/aryxan/DRISHTI/commit/0abf74d907cd2b609297b5f15989152658be1e9b) | Serve AI Investigation in the authenticated app and load each portal on demand |
| v1.0.40 | 31 Dec 2026, 20:53 | [9b06894](https://github.com/aryxan/DRISHTI/commit/9b06894a59c1f5fadfda59ad352cbf3a2ffddbb3) | feat(security-ui): add dedicated two-column Email tab with direct-email reply log |
| v1.0.39 | 31 Dec 2026, 20:43 | [1c862e5](https://github.com/aryxan/DRISHTI/commit/1c862e502da9b6efc4edd4e9d10428023b3cc454) | ui(profile): show Authenticator activated badge instead of disable button |
| v1.0.38 | 31 Dec 2026, 20:22 | [498ba8a](https://github.com/aryxan/DRISHTI/commit/498ba8a71239aeaa0f2003902a6fbd591550c8e3) | feat(security-ui): add mandatory TOTP gate, instant revoke logout, auditor email dispatch & quota meter |
| v1.0.37 | 31 Dec 2026, 20:04 | [25192a4](https://github.com/aryxan/DRISHTI/commit/25192a4b8695f4798fa884dfb4775eeb260216d8) | feat(portals): add AI Investigation Portal access assignment and post-login portal chooser |
| v1.0.36 | 31 Dec 2026, 10:48 | [3534638](https://github.com/aryxan/DRISHTI/commit/3534638a2e0fa8e21c48a937da01f6cfcacb4fab) | feat(auth-ui): add show/hide password toggle to signup, bootstrap, and reset forms |
| v1.0.35 | 31 Dec 2026, 04:48 | [f8a1b92](https://github.com/aryxan/DRISHTI/commit/f8a1b92b3f4c39278266f0c3b95e4ac436894d0d) | feat(landing): update Live Telecast and Forensic Portal slides to 2.90:1 ultrawide banners |
| v1.0.34 | 31 Dec 2026, 04:16 | [2058b50](https://github.com/aryxan/DRISHTI/commit/2058b50d42867c6c599ea76b5600acd93bade877) | feat(landing): add full-bleed ultrawide SEVA FIRST, National Grid, and Vision slides and center team grid |
| v1.0.33 | 31 Dec 2026, 02:59 | [c938db5](https://github.com/aryxan/DRISHTI/commit/c938db595c06caffae0e7dd23e4ee2b743e10a35) | style(theme,landing): switch dark mode to #1C1C1D charcoal and tighten team card gap |
| v1.0.32 | 30 Dec 2026, 21:42 | [367a9c7](https://github.com/aryxan/DRISHTI/commit/367a9c7a409b0bceaf3dc77ee9a58d81fd545b69) | Speed up browser video preview with worker reuse, caching, and progress |
| v1.0.31 | 30 Dec 2026, 21:29 | [2bc1047](https://github.com/aryxan/DRISHTI/commit/2bc104785b9b3760f55c347327353a5773233667) | Add portal dark mode, streamline login and OTP input, and restore camera evidence playback |
| v1.0.30 | 30 Dec 2026, 18:16 | [88fa833](https://github.com/aryxan/DRISHTI/commit/88fa833f94c4f6e90dfb2547b2efc7dd0bf2bc66) | Speed up dashboard reads with indexed feeds, grouped counts and on-demand tabs |
| v1.0.29 | 30 Dec 2026, 17:59 | [1d5d857](https://github.com/aryxan/DRISHTI/commit/1d5d85790e36869ee99bd8e1573e1b553db37e95) | Restore verified dashboard sessions for 72 hours and require OTP before password changes |
| v1.0.28 | 30 Dec 2026, 17:45 | [8a61f5d](https://github.com/aryxan/DRISHTI/commit/8a61f5dcfc44a40c28548f14facd5fbfb8b1f5c0) | Add per-user dashboard access rights checkboxes in Security Auditor |
| v1.0.27 | 30 Dec 2026, 17:32 | [b59299a](https://github.com/aryxan/DRISHTI/commit/b59299a57bc894695a159ce5583b951a84edb995) | Add Supabase signed-URL evidence endpoint and Investigation Dashboard video playback |
| v1.0.26 | 30 Dec 2026, 15:59 | [e3e7e68](https://github.com/aryxan/DRISHTI/commit/e3e7e68419a857357f084e0a5ed54f3d8eda7fb8) | Fallback cleanly on loginWithCredentials if backend rejects trusted_device_token |
| v1.0.25 | 30 Dec 2026, 15:45 | [167408d](https://github.com/aryxan/DRISHTI/commit/167408d5651de23eba481c58f1348299d2cef47b) | Fix OTP verify 'Extra inputs are not permitted' compatibility with older backend |
| v1.0.24 | 30 Dec 2026, 15:15 | [909872b](https://github.com/aryxan/DRISHTI/commit/909872b35909fb4d5397ad3ab81e73165d39bd25) | Add 3-day remember device option to skip email OTP |
| v1.0.23 | 30 Dec 2026, 13:55 | [8ff4c56](https://github.com/aryxan/DRISHTI/commit/8ff4c565b521ab4c35b492e4645f353873c9935e) | feat(landing,profile): match Command Center header/footer and fix ProfilePage date crash |
| v1.0.22 | 30 Dec 2026, 11:52 | [e0974bb](https://github.com/aryxan/DRISHTI/commit/e0974bbed2d494e3b694fc3683243595a9ba4955) | Apply UX4G institutional color tokens and table styling to SecurityAuditorView |
| v1.0.21 | 30 Dec 2026, 11:46 | [42fbfb5](https://github.com/aryxan/DRISHTI/commit/42fbfb53383a87cb1a19690d0846995dd230bcd6) | Apply UX4G institutional portal header, navy navigation, and 3-column footer |
| v1.0.20 | 30 Dec 2026, 11:36 | [dbea664](https://github.com/aryxan/DRISHTI/commit/dbea664a03e517f7e3636aee231687be825068d6) | Eliminate /health CORS preflight, retry transient probes, and ease frame polling |
| v1.0.19 | 30 Dec 2026, 11:30 | [7127844](https://github.com/aryxan/DRISHTI/commit/712784482f12cefa4a62643dd076ad974c7dcd3b) | Sync camera stream playback status and parallel health sync |
| v1.0.18 | 30 Dec 2026, 10:59 | [060c34c](https://github.com/aryxan/DRISHTI/commit/060c34ce8e38ea6442cfa136ccbeab37701c486b) | Avoid force-closing WS on missed pong and debounce stale banner |
| v1.0.17 | 30 Dec 2026, 10:52 | [743b14f](https://github.com/aryxan/DRISHTI/commit/743b14f3d3bf104b37f62bdb8260e0247fe67e84) | Redesign Command Centre UI, optimize bundle splitting, and improve WS/WHEP sync |
| v1.0.16 | 30 Dec 2026, 05:17 | [f332dea](https://github.com/aryxan/DRISHTI/commit/f332deac42b2cbca6716572334bc03ac93a9b71a) | Redesign employee profile modal and unify work status badges |
| v1.0.15 | 30 Dec 2026, 05:11 | [469c4b1](https://github.com/aryxan/DRISHTI/commit/469c4b162356dfeb8b48c27aa0214170ec24c35a) | Open notification full text in compact dialog and clamp long previews |
| v1.0.14 | 30 Dec 2026, 05:09 | [9e2edd2](https://github.com/aryxan/DRISHTI/commit/9e2edd2dda0e6e61e47dbf3536b285817801a206) | Redesign Security Auditor UI with enterprise design system |
| v1.0.13 | 30 Dec 2026, 05:02 | [6791eea](https://github.com/aryxan/DRISHTI/commit/6791eea156ec14272cbff1cdf6e1d4ca312626a1) | feat(notifications): show preview with click-to-expand and add admin delete notification |
| v1.0.12 | 30 Dec 2026, 04:55 | [17097e2](https://github.com/aryxan/DRISHTI/commit/17097e22093fa7c086aa370cc4f397c596347a24) | feat(notifications): add Pending Requests tab, Messages broadcast tab, and NotificationBell with live flash alerts |
| v1.0.11 | 30 Dec 2026, 04:48 | [09cc11b](https://github.com/aryxan/DRISHTI/commit/09cc11b624d5484a11c99cf874cd7deb670406bc) | feat(profile): add ProfilePage with availability status, fix Security Auditor footer, and bound audit trail |
| v1.0.10 | 30 Dec 2026, 04:36 | [759da21](https://github.com/aryxan/DRISHTI/commit/759da2183e6f9623fdb95d32f162c2b57bd21eb3) | feat(routing): role-based portal redirect, revolving DRISHTI loader, and auditor role assignment |
| v1.0.9 | 30 Dec 2026, 04:28 | [3c0fb92](https://github.com/aryxan/DRISHTI/commit/3c0fb92178c5a7224915c504b171497cbb4f9ddc) | feat(security): add 15m cooldown, auto-block, unlock/block emails, auditor password OTP, and login-only audit trail |
| v1.0.8 | 30 Dec 2026, 04:18 | [d9cacbb](https://github.com/aryxan/DRISHTI/commit/d9cacbba23e024f624e0fe3fdf52f867c51e9159) | feat(signup): remove phone requirement and send 6-digit email OTP on signup |
| v1.0.7 | 30 Dec 2026, 04:16 | [906fcaf](https://github.com/aryxan/DRISHTI/commit/906fcafeb215085f944aea8ca33860c075180b4a) | feat(auth): remove OTP Delivery Target and add Forgot Password email OTP flow |
| v1.0.6 | 30 Dec 2026, 04:08 | [a2c1ac8](https://github.com/aryxan/DRISHTI/commit/a2c1ac8c22045f0b542f11409533293c562d9f06) | feat(security): add Security Auditor portal, email-only OTP auth, and signup approval workflow |
| v1.0.5 | 28 Dec 2026, 23:28 | [323665c](https://github.com/aryxan/DRISHTI/commit/323665caacec8705168e9507e01b85807c884b7c) | Merge branch 'command-center' into main (ecd98ac) |
| v1.0.4 | 27 Dec 2026, 02:07 | [77d641a](https://github.com/aryxan/DRISHTI/commit/77d641a295147c1ee2e76ef9a24438809e4dbf27) | Merge branch 'command-center' into main (52b6a45) |
| v1.0.3 | 27 Dec 2026, 01:54 | [ec0df6d](https://github.com/aryxan/DRISHTI/commit/ec0df6d509dbce904cde6f3804230e4cfab537ab) | feat(map): integrate React Bits PinCluster overlay for live camera nodes |
| v1.0.2 | 27 Dec 2026, 01:51 | [5193d11](https://github.com/aryxan/DRISHTI/commit/5193d1115f70e8542f86c748041bfbfe06315731) | Merge branch 'command-center' into main (87ef96f) |
| v1.0.1 | 27 Dec 2026, 01:41 | [8804fb8](https://github.com/aryxan/DRISHTI/commit/8804fb84da87771307868d9c630d8930c92b0c2c) | Merge branch 'command-center' into main (includes gopal12390 updates) |
| v1.0.0 | 27 Dec 2026, 01:04 | [4207339](https://github.com/aryxan/DRISHTI/commit/4207339a19ff8d5e89171a9cd234926fef01acb7) | Merge branch 'command-center' into main |
