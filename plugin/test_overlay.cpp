// Loads the built plugin and prints the overlays it returns for the given paths.
#include <KOverlayIconPlugin>
#include <KPluginMetaData>
#include <QPluginLoader>

#include <QCoreApplication>
#include <QTextStream>
#include <QUrl>

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    QTextStream out(stdout);
    if (argc < 2) {
        out << "usage: test_overlay plugin.so [path...]\n";
        return 2;
    }
    // Same loading path as Dolphin: QPluginLoader::instance() cast to KOverlayIconPlugin.
    QPluginLoader loader(QString::fromLocal8Bit(argv[1]));
    QObject *root = loader.instance();
    if (!root) {
        out << "could not load: " << loader.errorString() << "\n";
        return 1;
    }
    auto *plugin = qobject_cast<KOverlayIconPlugin *>(root);
    if (!plugin) {
        out << "root object is not a KOverlayIconPlugin (Dolphin would ignore it)\n";
        return 1;
    }
    struct Holder {
        KOverlayIconPlugin *plugin;
    } result{plugin};
    out << "loaded plugin (as Dolphin does)\n";
    for (int i = 2; i < argc; ++i) {
        const QString path = QString::fromLocal8Bit(argv[i]);
        out << result.plugin->getOverlays(QUrl::fromLocalFile(path)).join(QLatin1Char(',')).leftJustified(18) << path << "\n";
    }
    return 0;
}
