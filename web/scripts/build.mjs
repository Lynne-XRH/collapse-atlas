import { build } from 'vite'
import { join } from 'node:path'
import { mkdir, writeFile } from 'node:fs/promises'
import { args, root, prepare } from './prepare.mjs'
import { audit } from './audit.mjs'

const opt = args()
const files = await prepare(opt)
const outDir = join(root, opt.standalone ? 'dist-arena' : 'dist')
// Never ask Vite to copy an arbitrary public directory.
await build({
  root,
  publicDir: false,
  build: { outDir },
  define: { __ARENA_ONLY__: JSON.stringify(opt.standalone) },
})
const dest = join(outDir, 'data')
await mkdir(dest, { recursive: true })
for (const [name, data] of Object.entries(files))
  await writeFile(join(dest, name), JSON.stringify(data) + '\n')
await audit(outDir, opt.standalone)
