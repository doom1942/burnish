# Third party notices

Pit Tools's own code uses only what comes with macOS and Python.

The downloadable app also contains Python, so that you do not have to install it.
It comes from
[python-build-standalone](https://github.com/astral-sh/python-build-standalone),
unchanged except that unused parts are left out and the Intel and Apple Silicon
versions are joined into one. The exact version is in
[app/python.json](app/python.json).

That Python includes these parts. Their full licences are inside the app, in
`Contents/Resources/python/licences`.

| Part | Licence |
|---|---|
| [Python](https://www.python.org) | PSF-2.0 |
| [OpenSSL](https://www.openssl.org) | Apache-2.0 |
| [Expat](https://libexpat.github.io) | MIT |
| [libffi](https://sourceware.org/libffi/) | MIT |
| [mpdecimal](https://www.bytereef.org/mpdecimal/) | BSD-2-Clause |
| [bzip2](https://sourceware.org/bzip2/) | bzip2-1.0.6 |
| [liblzma](https://tukaani.org/xz/) | 0BSD |
| [zlib](https://zlib.net) | Zlib |

`pittools burn --with` runs `cdrecord` or `growisofs` if you have installed them. They
are separate programs and are not included.
