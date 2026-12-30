import { FFmpeg } from '@ffmpeg/ffmpeg';
import core from '@ffmpeg/core?url';
import wasm from '@ffmpeg/core/wasm?url';

const previewCache = new Map<string, Blob>();
const MAX_CACHED_PREVIEWS = 10;

let sharedWorker: FFmpeg | null = null;
let sharedLoadPromise: Promise<FFmpeg> | null = null;

function getCacheKey(rawUrl: string): string {
  try {
    const parsed = new URL(rawUrl, location.href);
    return `${parsed.origin}${parsed.pathname}`;
  } catch {
    return rawUrl.split('?')[0];
  }
}

async function getLoadedWorker(): Promise<FFmpeg> {
  if (sharedWorker && sharedLoadPromise) {
    return sharedLoadPromise;
  }
  const worker = new FFmpeg();
  sharedWorker = worker;
  sharedLoadPromise = worker
    .load({
      coreURL: new URL(core, location.href).href,
      wasmURL: new URL(wasm, location.href).href,
    })
    .then(() => worker)
    .catch((err: unknown) => {
      sharedWorker = null;
      sharedLoadPromise = null;
      throw err;
    });
  return sharedLoadPromise;
}

function resetWorker() {
  if (sharedWorker) {
    try {
      sharedWorker.terminate();
    } catch {
      // ignore termination errors
    }
  }
  sharedWorker = null;
  sharedLoadPromise = null;
}

// Camera writers using MPEG-4 Part 2 produce MP4s that many browsers cannot decode.
// Convert only a local copy, in a worker, with no access to application credentials.
export async function makePreview(
  url: string,
  signal: AbortSignal,
  onProgress?: (status: string) => void
) {
  signal.throwIfAborted();
  const cacheKey = getCacheKey(url);
  const cached = previewCache.get(cacheKey);
  if (cached) {
    return cached;
  }

  onProgress?.('Downloading recording…');
  const res = await fetch(url, { credentials: 'omit', signal, referrerPolicy: 'no-referrer' });
  if (!res.ok || !res.body) throw new Error('Cannot read this clip. Refresh the link.');
  const totalBytes = Number(res.headers.get('content-length') || 0);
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
    if (totalBytes > 0) {
      const pct = Math.min(99, Math.round((size / totalBytes) * 100));
      onProgress?.(`Downloading recording (${pct}%)…`);
    }
  }
  const bytes = new Uint8Array(await new Blob(chunks).arrayBuffer());
  if (String.fromCharCode(...bytes.slice(4, 8)) !== 'ftyp') {
    throw new Error('This link did not return a playable MP4 file.');
  }
  signal.throwIfAborted();

  onProgress?.('Initializing video converter…');
  const worker = await getLoadedWorker();
  const handleProgress = ({ progress }: { progress: number }) => {
    if (Number.isFinite(progress) && progress >= 0) {
      const pct = Math.min(99, Math.round(progress * 100));
      onProgress?.(`Converting video (${pct}%)…`);
    }
  };
  worker.on('progress', handleProgress);

  const stopOnAbort = () => resetWorker();
  signal.addEventListener('abort', stopOnAbort, { once: true });
  try {
    onProgress?.('Converting video for browser playback…');
    await worker.writeFile('input.mp4', bytes);
    const result = await worker.exec(
      [
        '-v', 'error', '-protocol_whitelist', 'file', '-f', 'mov', '-i', 'input.mp4',
        '-map', '0:v:0', '-an', '-vf', 'scale=min(640\\,iw):-2', '-pix_fmt', 'yuv420p',
        '-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'zerolatency', '-crf', '28',
        '-movflags', '+faststart', '-fs', '64000000', 'preview.mp4',
      ],
      90000
    );
    if (result) throw new Error('Could not convert this camera recording.');
    const data = await worker.readFile('preview.mp4');
    if (typeof data === 'string' || data.byteLength >= 64000000) {
      throw new Error('The clip exceeds the compatibility preview limit.');
    }
    const blob = new Blob([new Uint8Array(data)], { type: 'video/mp4' });
    if (previewCache.size >= MAX_CACHED_PREVIEWS) {
      const oldestKey = previewCache.keys().next().value;
      if (oldestKey) previewCache.delete(oldestKey);
    }
    previewCache.set(cacheKey, blob);
    return blob;
  } finally {
    signal.removeEventListener('abort', stopOnAbort);
    worker.off('progress', handleProgress);
    try {
      await worker.deleteFile('input.mp4');
    } catch {
      // ignore cleanup error
    }
    try {
      await worker.deleteFile('preview.mp4');
    } catch {
      // ignore cleanup error
    }
  }
}
