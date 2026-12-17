"""
RC Entertainment — Servidor IPTV con proxy multi-estrategia + escudo antibloqueo
Uso: python server.py
"""
from http.server import HTTPServer, SimpleHTTPRequestHandler
import urllib.request, urllib.parse, urllib.error
import os, sys, threading, webbrowser, json, ssl, random

PORT = int(os.environ.get('PORT', 3000))
ROOT = os.path.dirname(os.path.abspath(__file__))

# ── User-Agents por estrategia ─────────────────────────────────────────────
UA = {
    'browser': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'vlc':     'VLC/3.0.20 LibVLC/3.0.20',
    'kodi':    'Kodi/20.2 (Windows NT 10.0; WOW64) App_Bitness/32 Version/20.2-Nexus-10.0.2-Git:20230828-9f2a328961',
    'tv':      'Mozilla/5.0 (SMART-TV; Linux; Tizen 6.0) AppleWebKit/538.1 (KHTML, like Gecko) Version/6.0 TV Safari/538.1',
    'mobile':  'Mozilla/5.0 (Linux; Android 13; SM-S918B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36',
    'mpegts':  'AppleCoreMedia/1.0.0.19H12 (Apple TV; U; CPU OS 15_7 like Mac OS X; en_us)',
}

# ── IPs latinoamericanas para X-Forwarded-For (engañar geo-checks simples) ─
LATAM_IPS = [
    # Colombia
    '181.49.0.1','190.24.0.1','186.84.0.1','200.21.0.1','181.129.0.1',
    '190.157.0.1','181.52.0.1','190.248.0.1','200.118.0.1','190.85.0.1',
    # México
    '187.188.0.1','200.68.0.1','189.216.0.1','201.116.0.1','187.141.0.1',
    # Argentina
    '181.168.0.1','200.49.0.1','190.191.0.1','181.46.0.1','200.55.0.1',
    # Brasil
    '177.136.0.1','200.147.0.1','187.0.0.1','189.6.0.1','177.70.0.1',
]

# ── Referers legítimos por dominio (para engañar referer-check) ────────────
def guess_referer(url):
    """Devuelve un referer plausible basado en el dominio del stream."""
    try:
        parsed = urllib.parse.urlparse(url)
        host   = parsed.netloc.lower()
        # Limpiar subdominio de streaming para usar el dominio principal
        parts  = host.split('.')
        if len(parts) >= 2:
            domain = '.'.join(parts[-2:])
        else:
            domain = host
        # Mapeo de dominios conocidos → su portal web
        PORTALS = {
            'claro.com':      'https://www.claro.com.co/personas/entretenimiento/clarovideo/',
            'rcnmedia':       'https://www.canalrcn.com/',
            'caracol':        'https://www.caracoltv.com/',
            'rtvc':           'https://www.senalcolombia.tv/',
            'telecafe':       'https://www.telecafe.gov.co/',
            'trece.tv':       'https://trece.tv/',
            'antena3':        'https://www.antena3.com/',
            'rtve.es':        'https://www.rtve.es/play/',
            'espn':           'https://www.espn.com/watch/',
            'winsports':      'https://winsports.co/',
            'fox':            'https://www.foxsports.com/',
            'tnt':            'https://www.tntlatam.com/',
            'discovery':      'https://www.discoveryplus.com/',
            'globo':          'https://globoplay.globo.com/',
            'univision':      'https://www.univision.com/',
            'telemundo':      'https://www.telemundo.com/',
        }
        for key, portal in PORTALS.items():
            if key in domain:
                return portal
        # Generar referer genérico del mismo dominio
        return f'https://{domain}/'
    except:
        return 'https://www.google.com/'

# SSL context que acepta certificados no válidos (común en streams IPTV)
SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE

# Configuración del proxy externo (se guarda en proxy_config.json)
CONFIG_FILE = os.path.join(ROOT, 'proxy_config.json')

def load_config():
    try:
        with open(CONFIG_FILE) as f:
            return json.load(f)
    except:
        return {'ext_proxy': '', 'timeout': 20}

def save_config(cfg):
    with open(CONFIG_FILE, 'w') as f:
        json.dump(cfg, f, indent=2)

config = load_config()


class RCHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    # ── Routing ──────────────────────────────────────────────────────────
    def do_OPTIONS(self):
        self.send_response(200)
        self._cors(); self.end_headers()

    def do_GET(self):
        p = urllib.parse.urlparse(self.path)
        if p.path == '/proxy':      self.handle_proxy(p)
        elif p.path == '/config':   self.handle_get_config()
        else:                       super().do_GET()

    def do_POST(self):
        p = urllib.parse.urlparse(self.path)
        if p.path == '/config':     self.handle_post_config()
        else:                       self.send_error(404)

    # ── GET /config ───────────────────────────────────────────────────────
    def handle_get_config(self):
        data = json.dumps(config).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self._cors(); self.end_headers()
        self.wfile.write(data)

    # ── POST /config ──────────────────────────────────────────────────────
    def handle_post_config(self):
        global config
        length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(length)
        try:
            new_cfg = json.loads(body)
            config.update(new_cfg)
            save_config(config)
            data = json.dumps({'ok': True, 'config': config}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self._cors(); self.end_headers()
            self.wfile.write(data)
            print(f'[Config] Proxy externo: {config.get("ext_proxy") or "desactivado"}')
        except Exception as e:
            self.send_error(400, str(e))

    # ── GET /proxy?url=...&ua=...&ref=... ─────────────────────────────────
    def handle_proxy(self, parsed):
        params = urllib.parse.parse_qs(parsed.query)
        url    = params.get('url',  [None])[0]
        ua_key = params.get('ua',   ['browser'])[0]
        ref    = params.get('ref',  [''])[0]

        if not url:
            self.send_error(400, 'Missing url'); return

        user_agent = UA.get(ua_key, UA['browser'])

        # ── Escudo antibloqueo ─────────────────────────────────────────────
        referer = ref or guess_referer(url)
        fake_ip = random.choice(LATAM_IPS)

        headers = {
            'User-Agent':       user_agent,
            'Accept':           '*/*',
            'Accept-Language':  'es-CO,es;q=0.9,en-US;q=0.8,en;q=0.7',
            'Accept-Encoding':  'gzip, deflate, br',
            'Connection':       'keep-alive',
            'Cache-Control':    'no-cache',
            'Pragma':           'no-cache',
            # Geo-spoof: muchos servidores IPTV simples confían en estos headers
            'X-Forwarded-For':  fake_ip,
            'X-Real-IP':        fake_ip,
            'CF-Connecting-IP': fake_ip,          # Cloudflare real-IP header
            'X-Client-IP':      fake_ip,
            'True-Client-IP':   fake_ip,          # Akamai
        }

        # Referer + Origin (crítico para servidores con CORS/referer-check)
        if ua_key in ('browser', 'mobile', 'tv'):
            headers['Referer'] = referer
            try:
                origin = urllib.parse.urlparse(referer)
                headers['Origin'] = f'{origin.scheme}://{origin.netloc}'
            except:
                pass
            # Headers Sec-Fetch que imitan Chrome real
            headers['Sec-Fetch-Dest']  = 'empty'
            headers['Sec-Fetch-Mode']  = 'cors'
            headers['Sec-Fetch-Site']  = 'cross-site'
            headers['Sec-CH-UA']       = '"Chromium";v="120", "Google Chrome";v="120", "Not-A.Brand";v="99"'
            headers['Sec-CH-UA-Mobile']= '?0'
            headers['Sec-CH-UA-Platform'] = '"Windows"'
        elif ua_key == 'vlc':
            headers['Icy-MetaData'] = '1'
        elif ua_key == 'kodi':
            headers['Referer'] = referer
            headers['X-Requested-With'] = 'XMLHttpRequest'

        # Range passthrough (para seekbar)
        if 'Range' in self.headers:
            headers['Range'] = self.headers['Range']

        # Construir opener con o sin proxy externo
        ext = config.get('ext_proxy', '').strip()
        if ext:
            handler = urllib.request.ProxyHandler({'http': ext, 'https': ext})
            opener = urllib.request.build_opener(handler, urllib.request.HTTPSHandler(context=SSL_CTX))
        else:
            opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=SSL_CTX))

        try:
            print(f'[🛡] {ua_key:7} | IP:{fake_ip:16} | {url[:70]}')
            req = urllib.request.Request(url, headers=headers)
            with opener.open(req, timeout=int(config.get('timeout', 20))) as resp:
                ct   = resp.headers.get('Content-Type', 'application/octet-stream')
                data = resp.read()

                is_m3u8 = ('mpegurl' in ct.lower() or
                            url.split('?')[0].lower().endswith('.m3u8') or
                            (len(data) > 7 and data[:7] == b'#EXTM3U'))
                if is_m3u8:
                    data = self._rewrite_m3u8(data, url, ua_key, ref)
                    ct   = 'application/vnd.apple.mpegurl'

                status = resp.status if hasattr(resp, 'status') else 200
                self.send_response(status)
                self.send_header('Content-Type', ct)
                self.send_header('Content-Length', str(len(data)))
                self._cors(); self.end_headers()
                self.wfile.write(data)

        except urllib.error.HTTPError as e:
            print(f'[Proxy] HTTP {e.code} — {url[:80]}')
            self.send_error(e.code, str(e.reason))
        except Exception as e:
            print(f'[Proxy] Error — {e} — {url[:80]}')
            self.send_error(502, str(e))

    # ── M3U8 rewriter ─────────────────────────────────────────────────────
    def _rewrite_m3u8(self, data, base_url, ua_key, ref):
        base      = base_url.rsplit('/', 1)[0] + '/'
        scheme    = 'https' if base_url.startswith('https') else 'http'
        # Referer heredado: usar el del stream padre
        inherited_ref = ref or guess_referer(base_url)
        lines = data.decode('utf-8', errors='replace').splitlines()
        out   = []
        for line in lines:
            s = line.strip()
            if s and not s.startswith('#'):
                if s.startswith('http://') or s.startswith('https://'):
                    abs_url = s
                elif s.startswith('//'):
                    abs_url = scheme + ':' + s
                else:
                    abs_url = base + s
                enc = urllib.parse.quote(abs_url, safe='')
                ref_enc = urllib.parse.quote(inherited_ref, safe='')
                line = f'http://localhost:{PORT}/proxy?url={enc}&ua={ua_key}&ref={ref_enc}'
            out.append(line)
        return '\n'.join(out).encode('utf-8')

    def _cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', '*')

    def log_message(self, fmt, *args):
        pass  # silenciar logs de archivos estáticos


def open_browser():
    import time; time.sleep(1.2)
    webbrowser.open(f'http://localhost:{PORT}')

if __name__ == '__main__':
    os.chdir(ROOT)
    ext = config.get('ext_proxy', '')
    print(f'\n🎬  RC Entertainment — Servidor IPTV local')
    print(f'    URL           : http://localhost:{PORT}')
    print(f'    Proxy externo : {ext if ext else "desactivado"}')
    print(f'    Estrategias   : browser | vlc | kodi | tv | mobile | mpegts')
    print(f'    🛡 Escudo     : X-Forwarded-For con {len(LATAM_IPS)} IPs LATAM + Referer inteligente')
    print(f'    Presiona Ctrl+C para detener\n')
    # Abrir navegador solo en modo local (no en Railway/nube)
    if os.environ.get('PORT') is None:
        threading.Thread(target=open_browser, daemon=True).start()
    try:
        HTTPServer(('', PORT), RCHandler).serve_forever()
    except KeyboardInterrupt:
        print('\nServidor detenido.')
