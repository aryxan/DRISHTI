import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'

function git(...args: string[]) {
  try {
    return execFileSync('git', args, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim()
  } catch {
    return ''
  }
}

// The two deployment branches had identical portal files at v1.0.49.
// Count only frontend revisions after that point, never unrelated backend pushes.
const previous = new Set([
  'b0dabb0ddd799053d3cdc5366c9a9b14bcc853d0',
  'c29e3dac8cc273f0eaf9d3c66fa4fb4cc5b83c82',
])

export function buildInfo() {
  const { version } = JSON.parse(readFileSync('package.json', 'utf8')) as { version: string }
  const head = git('rev-parse', 'HEAD')
  const sha = process.env.VERCEL_GIT_COMMIT_SHA || head
  const commit = /^[a-f0-9]{40}$/i.test(sha) ? sha : null
  const revisions = head && head === sha
    ? git('log', '--first-parent', '--format=%H %cI', '--', '.').split('\n')
    : []
  const distance = revisions.findIndex(row => previous.has(row.split(' ')[0]))
  const updated = revisions[0]?.split(' ')[1]
  const fallback = commit ? `${version}+git.${commit.slice(0, 7)}` : version
  const built = new Date().toISOString()
  return {
    version: distance > 0 ? `1.0.${49 + distance}` : fallback,
    commit,
    updated: updated || built,
    built,
    timestampLabel: updated ? 'Last updated' : 'Built',
  }
}
