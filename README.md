# ScriptureLibraryQt
A library app that syncs with the Gospel Library of the Church of Jesus Christ of Latter-day Saints for Linux. Made to navigate and read the same content found on the Gospel Library after being downloaded, so as to have it run on a Linux-native app and be used offline. Built using the Qt library for seamless integration into Qt-based desktops and made to be X11/Wayland independent.
## About
Scripture Library is meant to allow Linux users to have a native app where they can download and view content from the Church of Jesus Christ of Latter-day Saints Gospel Library website without the need for a web-browser and without the need for a constant internet connection.
The main goals are:
- a native Gospel Library experience
- lightweight
- ability to read downloaded content offline

It is my hope and prayer that this will allow many of God's Children to have grater access to the Divinely inspired texts of the Church of Jesus Christ of Latter-day Saints and gain a deeper connection with their Savior Jesus Christ though using this tool I am sharing with them.

All of the content is scraped from the Church of Jesus Christ of Latter-day Saints Gospel Library website. I do not claim to own any copyrights of any of the content scraped from the website including written text, illustrations, and media, nor is it used for any commercial or financial gain. I only hope to provide greater access to that which is already free for public access and to help share those things that the Church of Jesus Christ of Latter-day Saints wants shared. This is also a personal project and was not commissioned nor endorsed by nor made in collaboration with the Church of Jesus Christ of Latter-day Saints. I also strive to keep all of the written text, illustrations, and media as close to their original form as possible without any omissions nor additions to the best of my knowledge.
This software is distributed under the General Public License. It comes with no warranty and no guarantee. I do not hold any responsibility for your use of this software, for any risks associated with its use, or for any content alteration caused by the software.

This software was originally written with the help of AI and was afterwards edited and modified by me.
## Installation
This program depends on the following dependencies:
- python
- pyside6
- python-beautifulsoup4
- qt6-multimedia
- qt6-svg
- libnotify

The PKGBUILD file is currently only Archlinux compatible, although I hope to port it to many other Linux distributions in the future. Before installing to your system, ensure you have the necessary dependencies installed to your system. (The package names may vary depending on the Linux distribution.) To install on any other distribution, you can write your own PKGBUILD equivalent or simply make the main program executable through running, in the base directory:
```bash
chmod +x src/src/app.py
```
For installation onto an Archlinux system, in the base directory run:
```bash
makepkg -si
```
## Future Plans
Future features include:
- Better visual adjustment including:
  - text size
  - background and text color
  - font choice
- An option to remove downloaded content
- Easy transition between languages
- Media player for audio and video
- Accessibility to other Linux distributions
- A GTK version
- An offline text-to-speech reader
## Contrbuting
If you would like to contribute, you may write to me at frivera4@byu.edu
A separate git repository for a GTK version would also be appropriate.
Don't worry about any financial support. I don't drink coffee ; )
