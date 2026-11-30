# Author: FR-4 <frivera4@byu.edu>
pkgname=scripturelibrary
pkgver=1.0.0
pkgrel=1
pkgdesc="A library app that syncs with the Gospel Library of the Church of Jesus Christ of Latter-day Saints for Linux. Made to navigate and read the same content found on the Gospel Library after being downloaded, so as to have it run on a Linux-native app and be used offline. Built using the Qt library for seamless integration into Qt-based desktops and made to be X11/Wayland independant."
arch=('any')
license=('GPL-3.0')
depends=('python' 'pyside6' 'python-beautifulsoup4' 'qt6-multimedia' 'qt6-svg' 'libnotify')

package() {
    # 1. Install application sources
    install -dm755 "$pkgdir/usr/share/scripturelibrary/src"
    install -dm755 "$pkgdir/usr/share/scripturelibrary/assets"

    install -m644 "$srcdir/src/scraper.py" "$pkgdir/usr/share/scripturelibrary/src/scraper.py"
    install -m644 "$srcdir/src/notifications.py" "$pkgdir/usr/share/scripturelibrary/src/notifications.py"
    install -m644 "$srcdir/src/main_window.py" "$pkgdir/usr/share/scripturelibrary/src/main_window.py"
    install -m755 "$srcdir/src/app.py" "$pkgdir/usr/share/scripturelibrary/src/app.py"

    install -m644 "$srcdir/assets/style.qss" "$pkgdir/usr/share/scripturelibrary/assets/style.qss"
    install -m644 "$srcdir/assets/scripturelibrary.svg" "$pkgdir/usr/share/scripturelibrary/assets/scripturelibrary.svg"
    if [ -f "$srcdir/assets/scripturelibrary.png" ]; then
        install -m644 "$srcdir/assets/scripturelibrary.png" "$pkgdir/usr/share/scripturelibrary/assets/scripturelibrary.png"
    fi

    # 2. Executable launcher in /usr/bin
    install -dm755 "$pkgdir/usr/bin"
    cat << 'BIN_EOF' > "$pkgdir/usr/bin/scripturelibrary"
#!/usr/bin/env sh
exec python3 /usr/share/scripturelibrary/src/app.py "$@"
BIN_EOF
    chmod 755 "$pkgdir/usr/bin/scripturelibrary"

    # 3. Desktop Entry and Icons (SVG & PNG in standard freedesktop directories)
    install -Dm644 "$srcdir/assets/scripturelibrary.desktop" "$pkgdir/usr/share/applications/scripturelibrary.desktop"
    install -Dm644 "$srcdir/assets/scripturelibrary.svg" "$pkgdir/usr/share/icons/hicolor/scalable/apps/scripturelibrary.svg"
    install -Dm644 "$srcdir/assets/scripturelibrary.svg" "$pkgdir/usr/share/pixmaps/scripturelibrary.svg"

    if [ -f "$srcdir/assets/scripturelibrary.png" ]; then
        install -Dm644 "$srcdir/assets/scripturelibrary.png" "$pkgdir/usr/share/icons/hicolor/256x256/apps/scripturelibrary.png"
        install -Dm644 "$srcdir/assets/scripturelibrary.png" "$pkgdir/usr/share/pixmaps/scripturelibrary.png"
    fi
}
