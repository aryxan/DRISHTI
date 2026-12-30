# React + TypeScript + Vite

This template provides a minimal setup to get React working in Vite with HMR and some Oxlint rules.

Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react) uses [Oxc](https://oxc.rs)
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react-swc) uses [SWC](https://swc.rs/)

## React Compiler

The React Compiler is not enabled on this template because of its impact on dev & build performances. To add it, see [this documentation](https://react.dev/learn/react-compiler/installation).

## Expanding the Oxlint configuration

If you are developing a production application, we recommend enabling type-aware lint rules by installing `oxlint-tsgolint` and editing `.oxlintrc.json`:

```json
{
  "$schema": "./node_modules/oxlint/configuration_schema.json",
  "plugins": ["react", "typescript", "oxc"],
  "options": {
    "typeAware": true
  },
  "rules": {
    "react/rules-of-hooks": "error",
    "react/only-export-components": ["warn", { "allowConstantExport": true }]
  }
}
```

See the [Oxlint rules documentation](https://oxc.rs/docs/guide/usage/linter/rules) for the full list of rules and categories.

### Evidence playback

The incident viewer uses the authenticated event ID to retrieve uploaded media, direct HTTPS links or temporary storage URLs. For private Supabase clips, configure the backend project URL, service key and evidence bucket. Store the object key or the bucket and key together. The backend also renews signed URLs for that project and bucket. A local camera filesystem path is not a web-accessible recording.

The browser tries native playback first. If the video codec is unsupported, a worker uses the bundled [FFmpeg WebAssembly build](https://github.com/ffmpegwasm/ffmpeg.wasm) to create a silent H.264 preview in memory. It loads on demand and needs browser read access to the media URL, including CORS permission for cross-origin storage. The input limit is 50 MB. The original clip and SHA-256 remain unchanged. For faster playback, record H.264 MP4 at the source.

Use Node 22 or newer. The pinned FFmpeg packages and their licenses are listed in the lockfile.
