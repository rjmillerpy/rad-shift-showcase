"""The scripts widget runtimes load from a CDN: exact versions, with integrity hashes.

Each hash was checked against the file in the package's npm tarball (2026-12-01).
With `integrity`, a browser refuses a file that isn't the one we checked.
Use files that are in the package: a CDN's own minified copy ("typescript.min.js")
is generated on request and may change.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class RuntimeScript:
    url: str
    integrity: str

    @property
    def tag(self) -> str:
        # crossorigin: browsers check integrity only on CORS responses.
        return (
            f'<script src="{self.url}" integrity="{self.integrity}" '
            'crossorigin="anonymous"></script>'
        )


SQLJS_BASE_URL = "https://cdnjs.cloudflare.com/ajax/libs/sql.js/1.10.3/"

REACT = RuntimeScript(
    "https://unpkg.com/react@18.3.1/umd/react.development.js",
    "sha384-hD6/rw4ppMLGNu3tX5cjIb+uRZ7UkRJ6BPkLpg4hAu/6onKUg4lLsHAs9EBPT82L",
)
REACT_DOM = RuntimeScript(
    "https://unpkg.com/react-dom@18.3.1/umd/react-dom.development.js",
    "sha384-u6aeetuaXnQ38mYT8rp6sbXaQe3NL9t+IBXmnYxwkUI2Hw4bsp2Wvmx4yRQF1uAm",
)
BABEL = RuntimeScript(
    "https://unpkg.com/@babel/standalone@7.29.14/babel.min.js",
    "sha384-NFMPdlT9NRMyYGArFJIgafm5emdRea6aGKLXhUrnDhERRKmOn3QJsnCiZpc1+CD9",
)
VUE = RuntimeScript(
    "https://unpkg.com/vue@3.5.45/dist/vue.global.js",
    "sha384-F9L1wQ1QNRvYFT4m6vTyK8K9asC+aPRiil4wANKiVvfggNHWNf7yyucN6JO2hauP",
)
TYPESCRIPT = RuntimeScript(
    "https://cdn.jsdelivr.net/npm/typescript@5.9.3/lib/typescript.js",
    "sha384-Yg0BGB+SQCw1lz4F661kuVHS51P4j4dWPI8RCyS0Q2QEsFz+7dpr8bpy8trhXITY",
)
PYODIDE = RuntimeScript(
    "https://cdn.jsdelivr.net/pyodide/v0.27.5/full/pyodide.js",
    "sha384-rm4QcPMX69sqmX2kWiJa3BF02sgdJkVyATWkw5NHAxBUAvmLXhToWZYaP2wCcyEe",
)
RUBY = RuntimeScript(
    "https://cdn.jsdelivr.net/npm/ruby-head-wasm-wasi@2.3.0/dist/browser.script.iife.js",
    "sha384-16kyaxa0l8WazkI87s2hb9QpE4QdkhuyEREFsH3J5AwKXXW9AAYDMDsdZtxrS0vI",
)
SQLJS = RuntimeScript(
    SQLJS_BASE_URL + "sql-wasm.js",
    "sha384-8D3Rsfo535FqoC1pHCCQMrNf75UgzyoG/HQm9zOzITRrz3QKzecc2E7JXKGCXoWu",
)
FENGARI = RuntimeScript(
    "https://cdn.jsdelivr.net/npm/fengari-web@0.1.4/dist/fengari-web.js",
    "sha384-aqYZ5bBpWDOXcXQUTRXOLnaFjrqrMw1BiHjk/1cz75A3ytQtdNkW1QfTe7kTlLR6",
)
JSCPP = RuntimeScript(
    "https://cdn.jsdelivr.net/npm/JSCPP@2.0.2/dist/JSCPP.js",
    "sha384-jfEnQhMiQ/HKPr0vwfolR3WvtEOfvcdfckHCbvr0os0bgNowHhz4r1DPRdKJrd4Z",
)
