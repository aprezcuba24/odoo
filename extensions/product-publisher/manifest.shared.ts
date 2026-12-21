import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { loadEnv } from 'vite'

const rootDir = path.dirname(fileURLToPath(import.meta.url))

export function loadBuildEnv(mode: string): Record<string, string> {
  return loadEnv(mode, rootDir, '')
}

const DEFAULT_ODOO_ORIGIN = 'http://localhost:8069'

function parseOdooOrigin(raw: string): string | null {
  const trimmed = raw.trim()
  if (!trimmed) return null
  try {
    return new URL(trimmed).origin
  } catch {
    return null
  }
}

export function resolveOdooOrigins(): string[] {
  const rawList = process.env.VITE_ODOO_ORIGINS?.trim()
  const source = rawList || process.env.VITE_ODOO_ORIGIN || DEFAULT_ODOO_ORIGIN
  const seen = new Set<string>()
  const origins: string[] = []

  for (const token of source.split(',')) {
    const origin = parseOdooOrigin(token)
    if (!origin || seen.has(origin)) continue
    seen.add(origin)
    origins.push(origin)
  }

  return origins.length > 0 ? origins : [DEFAULT_ODOO_ORIGIN]
}

export function buildManifest(): Record<string, unknown> {
  const odooOrigins = resolveOdooOrigins()
  const odooMatches = odooOrigins.map((origin) => `${origin}/*`)

  return {
    manifest_version: 3,
    name: 'Publicador de productos',
    description:
      'Recibe productos desde Odoo y los prepara para publicar (WhatsApp Web).',
    version: '0.1.0',
    icons: {
      '16': 'icons/icon16.png',
      '48': 'icons/icon48.png',
      '128': 'icons/icon128.png',
    },
    action: {
      default_popup: 'popup.html',
      default_title: 'Publicador de productos',
      default_icon: {
        '16': 'icons/icon16.png',
        '48': 'icons/icon48.png',
        '128': 'icons/icon128.png',
      },
    },
    background: {
      service_worker: 'background.js',
      type: 'module',
    },
    permissions: ['storage', 'tabs'],
    host_permissions: ['https://web.whatsapp.com/*', ...odooMatches],
    content_scripts: [
      {
        matches: ['https://web.whatsapp.com/*'],
        js: ['content.js'],
        run_at: 'document_idle',
      },
      {
        matches: odooMatches,
        js: ['odoo-bridge.js'],
        run_at: 'document_idle',
      },
    ],
  }
}

export { rootDir }
