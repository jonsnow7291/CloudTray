"""Which icon goes with a file, from its extension. What is not known gets the general file icon."""
import os

# icon name (see assets/icons) -> extensions
GROUPS = {
    "image": "png jpg jpeg gif webp svg bmp tif tiff heic heif avif ico raw cr2 nef psd xcf",
    "video": "mp4 mkv mov avi webm m4v wmv flv mpg mpeg 3gp",
    "audio": "mp3 wav ogg oga flac m4a aac opus wma mid midi",
    "document": "pdf doc docx odt rtf txt md epub pages tex log",
    "sheet": "xls xlsx ods csv tsv numbers",
    "slides": "ppt pptx odp key",
    "code": "py js mjs ts jsx tsx html htm css scss json xml yml yaml toml ini sh bash zsh fish c h cpp hpp cc java "
            "kt rs go rb php sql ipynb lua pl swift cs",
    "archive": "zip rar 7z tar gz tgz bz2 xz zst iso deb rpm apk jar appimage",
}
BY_EXTENSION = {ext: icon for icon, exts in GROUPS.items() for ext in exts.split()}


def icon_for(name, folder=False):
    """Name of the icon for a file called `name` (a path is fine). `folder` says what has no extension is a folder."""
    ext = os.path.splitext(name.rstrip("/"))[1].lower().lstrip(".")
    return BY_EXTENSION.get(ext) or ("folder" if folder and not ext else "file")
