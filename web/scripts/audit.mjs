import { readdir, readFile } from 'node:fs/promises'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import assert from 'node:assert/strict'
import { names, root, validateArena, forbidPrivate } from './prepare.mjs'

export async function audit(dir = join(root, 'dist'), solo = false) {
  const todo = new Set(solo ? ['arena.json'] : names)
  const inspect = async (sub = '') => {
    for (const f of await readdir(join(dir, sub), { withFileTypes: true })) {
      const path = sub + f.name
      assert(
        !f.isSymbolicLink() && !/arena-key|\.env|\.map$|\.npy$|\.sqlite|credentials/i.test(path),
        'Forbidden file: ' + path,
      )
      if (f.isDirectory()) {
        await inspect(path + '/')
        continue
      }
      const text = await readFile(join(dir, path), 'utf8')
      assert(
        !/["']answers["']\s*:\s*\{|\b[0-9a-f]{32}["']\s*:\s*\{|\bsk-[a-zA-Z0-9_-]{28,}|-----BEGIN [A-Z ]*PRIVATE KEY/.test(
          text,
        ),
        'Possible private record in ' + path,
      )
      if (solo && path.endsWith('.js'))
        assert(
          !/algorithmic_vendi_score|visual_vendi_score|nash_distribution|spearman_rho|T1_DIVERSE|hivemind|NO EMBEDDING/.test(
            text,
          ),
          'Research payload in blind-only build',
        )
      if (solo && path.startsWith('assets/'))
        assert(
          !/(Overview|StarMap|Hivemind|Scissors|Methods|Tracks|Intervention|CrossCheck|statistics)-/.test(
            path,
          ),
          'Research component in blind-only build',
        )
      if (path.startsWith('data/')) {
        assert(todo.delete(path.slice(5)), 'Unexpected public data: ' + path)
        const data = JSON.parse(text)
        forbidPrivate(data)
        if (path === 'data/arena.json') validateArena(data)
      } else assert(/^(index\.html|assets\/[\w.-]+\.(js|css))$/.test(path), 'Unexpected output: ' + path)
    }
  }
  await inspect()
  assert.equal(todo.size, 0, 'Missing public data')
  console.log('Static package audit OK · anonymous payload checked, no private mapping')
}
if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const solo = process.argv.includes('--arena-only')
  await audit(join(root, solo ? 'dist-arena' : 'dist'), solo)
}
