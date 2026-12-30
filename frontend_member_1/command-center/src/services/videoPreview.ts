import { FFmpeg } from '@ffmpeg/ffmpeg';
import core from '@ffmpeg/core?url';
import wasm from '@ffmpeg/core/wasm?url';

// Camera writers using MPEG-4 Part 2 produce MP4s that many browsers cannot decode.
// Convert only a local copy, in a worker, with no access to application credentials.
export async function makePreview(url: string, signal: AbortSignal) {
  signal.throwIfAborted();
  const res = await fetch(url, { credentials: 'omit', signal, referrerPolicy: 'no-referrer' });
  if (!res.ok || !res.body) throw new Error('Cannot read this clip. Refresh the link.');
  const reader = res.body.getReader();
  const chunks: Uint8Array<ArrayBuffer>[] = [];
  let size = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > 50 * 1024 * 1024) {
      await reader.cancel();
      throw new Error('Compatibility preview is limited to 50 MB.');
    }
    chunks.push(value);
  }
  const bytes = new Uint8Array(await new Blob(chunks).arrayBuffer());
  if (String.fromCharCode(...bytes.slice(4, 8)) !== 'ftyp') {
    throw new Error('This link did not return a playable MP4 file.');
  }
  signal.throwIfAborted();
  const worker = new FFmpeg();
  const stop = () => worker.terminate();
  signal.addEventListener('abort', stop, { once: true });
  try {
    await worker.load({
      coreURL: new URL(core, location.href).href,
      wasmURL: new URL(wasm, location.href).href,
    });
    await worker.writeFile('input.mp4', bytes);
    const result = await worker.exec([
      '-v', 'error', '-protocol_whitelist', 'file', '-f', 'mov', '-i', 'input.mp4',
      '-map', '0:v:0', '-an', '-vf', 'scale=min(960\\,iw):-2', '-pix_fmt', 'yuv420p',
      '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '23', '-fs', '64000000', 'preview.mp4',
    ], 90000);
    if (result) throw new Error('Could not convert this camera recording.');
    const data = await worker.readFile('preview.mp4');
    if (typeof data === 'string' || data.byteLength >= 64000000) {
      throw new Error('The clip exceeds the compatibility preview limit.');
    }
    return new Blob([new Uint8Array(data)], { type: 'video/mp4' });
  } finally {
    signal.removeEventListener('abort', stop);
    stop();
  }
}
