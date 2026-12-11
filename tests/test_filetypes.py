import os
import unittest

from cloudtray import filetypes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class FileTypeTests(unittest.TestCase):
    def test_common_extensions_get_their_icon(self):
        for name, icon in (("a.png", "image"), ("movie.MKV", "video"), ("song.flac", "audio"), ("informe.pdf", "document"),
                           ("carta.docx", "document"), ("cuentas.xlsx", "sheet"), ("charla.pptx", "slides"),
                           ("main.py", "code"), ("backup.tar.gz", "archive"), ("Docs/sub/foto.JPG", "image")):
            self.assertEqual(filetypes.icon_for(name), icon, name)

    def test_what_is_not_known_gets_the_general_icon(self):
        for name in ("data.xyz", "README", ".bashrc", "weird.", "a.b.c.unknown"):
            self.assertEqual(filetypes.icon_for(name), "file", name)

    def test_a_name_without_extension_is_a_folder_only_when_it_may_be_one(self):
        self.assertEqual(filetypes.icon_for("Proyectos/Fotos", folder=True), "folder")
        self.assertEqual(filetypes.icon_for("Proyectos/Fotos/", folder=True), "folder")
        self.assertEqual(filetypes.icon_for("Proyectos/Fotos", folder=False), "file")
        self.assertEqual(filetypes.icon_for("notas.txt", folder=True), "document", "a file keeps its own icon")

    def test_every_icon_it_can_answer_exists(self):
        names = set(filetypes.GROUPS) | {"file", "folder", "trash"}
        for name in names:
            self.assertTrue(os.path.exists(f"{ROOT}/cloudtray/assets/icons/{name}.svg"), name)


if __name__ == "__main__":
    unittest.main()
