// Dolphin / KDE context menu for CloudTray: only shown for items inside a managed folder.
#include <KAbstractFileItemActionPlugin>
#include <KFileItemListProperties>
#include <KPluginFactory>

#include <QAction>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLocale>
#include <QMenu>
#include <QProcess>
#include <QStandardPaths>

class CloudTrayMenu : public KAbstractFileItemActionPlugin
{
    Q_OBJECT
public:
    explicit CloudTrayMenu(QObject *parent, const QVariantList &)
        : KAbstractFileItemActionPlugin(parent)
    {
    }

    QList<QAction *> actions(const KFileItemListProperties &props, QWidget *parentWidget) override
    {
        QString base = qEnvironmentVariable("XDG_STATE_HOME");
        if (base.isEmpty()) {
            base = QDir::homePath() + QStringLiteral("/.local/state");
        }
        QFile f(base + QStringLiteral("/cloudtray/overlay.json"));
        if (!f.open(QIODevice::ReadOnly)) {
            return {};
        }
        const QJsonObject state = QJsonDocument::fromJson(f.readAll()).object();

        // A single local folder outside the clouds can be backed up.
        if (props.urlList().size() == 1 && props.urlList().first().isLocalFile()) {
            const QString folder = QDir::cleanPath(props.urlList().first().toLocalFile());
            if (canBackUp(folder, state)) {
                return backupMenu(folder, state, parentWidget);
            }
        }

        QStringList paths;
        bool allMount = true; // free / download apply to any item of a mount
        bool allGdocs = true; // Google documents appear in a mount as empty Office files
        bool anyForeign = false; // documents owned by someone else cannot be replaced
        const QStringList foreign = foreignPaths(state.value(QStringLiteral("mounts")).toArray());
        bool allTopFolder = true; // in a sync drive only first-level folders can be freed
        for (const QUrl &url : props.urlList()) {
            if (!url.isLocalFile()) {
                return {};
            }
            const QString path = QDir::cleanPath(url.toLocalFile());
            const QString mount = rootOf(path, state.value(QStringLiteral("mounts")).toArray());
            const QString sync = rootOf(path, state.value(QStringLiteral("syncs")).toArray());
            if (mount.isEmpty() && sync.isEmpty()) {
                return {};
            }
            allMount = allMount && !mount.isEmpty();
            const bool top = !sync.isEmpty() && path != sync && !path.mid(sync.size() + 1).contains(QLatin1Char('/'));
            allTopFolder = allTopFolder && top && QFileInfo(path).isDir();
            const QFileInfo info(path);
            allGdocs = allGdocs && info.isFile() && info.size() == 0
                && QStringList{QStringLiteral("docx"), QStringLiteral("xlsx"), QStringLiteral("pptx")}.contains(info.suffix().toLower());
            anyForeign = anyForeign || foreign.contains(path);
            paths << path;
        }
        if (paths.isEmpty()) {
            return {};
        }

        const bool es = spanish(state);
        auto *menu = new QMenu(QStringLiteral("CloudTray"), parentWidget);
        menu->setIcon(QIcon::fromTheme(QStringLiteral("cloudtray")));
        QMenu *target = menu; // where add() puts the next action
        QMenu *downloads = nullptr;
        auto toDownloads = [&] {
            if (!downloads) {
                downloads = menu->addMenu(QIcon::fromTheme(QStringLiteral("folder-download")),
                                          es ? QStringLiteral("Descargas") : QStringLiteral("Downloads"));
            }
            target = downloads;
        };
        auto add = [&](const QString &action, const QString &icon, const QString &text) {
            QAction *a = target->addAction(QIcon::fromTheme(icon), text);
            connect(a, &QAction::triggered, this, [action, paths] {
                QProcess::startDetached(program(),
                                        QStringList{QStringLiteral("action"), action} + paths);
            });
        };
        if (!anyForeign && (allMount || allTopFolder)) {
            toDownloads();
            const QJsonArray mounts = state.value(QStringLiteral("mounts")).toArray();
            const bool offline = allMount && (isKeptOffline(paths.first(), mounts) || isInOfflineFolder(paths.first(), mounts));
            add(QStringLiteral("free"), QStringLiteral("edit-clear-all"),
                offline   ? (es ? QStringLiteral("Quitar de este PC (copia sin conexión)") : QStringLiteral("Remove from this PC (offline copy)"))
                : allMount ? (es ? QStringLiteral("Liberar caché (sigue en la nube)") : QStringLiteral("Clear cache (stays in the cloud)"))
                           : (es ? QStringLiteral("Dejar solo en la nube") : QStringLiteral("Keep only in the cloud")));
        }
        if (allMount && allGdocs) {
            target = menu;
            add(QStringLiteral("convert"), QStringLiteral("document-edit"),
                es ? QStringLiteral("Convertir en copia editable") : QStringLiteral("Convert to an editable copy"));
            if (!anyForeign) {
                add(QStringLiteral("replace"), QStringLiteral("document-replace"),
                    es ? QStringLiteral("Convertir y reemplazar…") : QStringLiteral("Convert and replace…"));
            }
        }
        // someone else's document: the only thing offered is making your own copy
        if (anyForeign) {
            if (menu->isEmpty()) {
                delete menu;
                return {};
            }
            return {menu->menuAction()};
        }
        if (allMount) {
            toDownloads();
            add(QStringLiteral("download"), QStringLiteral("download"),
                es ? QStringLiteral("Descargar por ahora (temporal)") : QStringLiteral("Download for now (temporary)"));
        }
        const QString root = paths.size() == 1 ? rootOf(paths.first(), state.value(QStringLiteral("mounts")).toArray()) : QString();
        // folders can be kept offline; files only when they were taken out of an offline folder
        if (!root.isEmpty() && paths.first() != root
            && (QFileInfo(paths.first()).isDir() || isInOfflineFolder(paths.first(), state.value(QStringLiteral("mounts")).toArray()))
            && !isKeptOffline(paths.first(), state.value(QStringLiteral("mounts")).toArray())) {
            toDownloads();
            add(QStringLiteral("offline"), QStringLiteral("folder-download"),
                es ? QStringLiteral("Disponible sin conexión…") : QStringLiteral("Make available offline…"));
        }
        if (!root.isEmpty() && isKeptOffline(paths.first(), state.value(QStringLiteral("mounts")).toArray())) {
            toDownloads();
            add(QStringLiteral("open-offline"), QStringLiteral("folder-open"),
                es ? QStringLiteral("Abrir copia sin conexión") : QStringLiteral("Open offline copy"));
        }
        target = menu;
        // links are built for Google Drive only
        if (!root.isEmpty() && paths.first() != root && isGoogle(root, state.value(QStringLiteral("mounts")).toArray())) {
            add(QStringLiteral("web"), QStringLiteral("internet-web-browser"),
                es ? QStringLiteral("Ver en la web") : QStringLiteral("View on the web"));
            target = menu->addMenu(QIcon::fromTheme(QStringLiteral("document-share")),
                                   es ? QStringLiteral("Enlaces") : QStringLiteral("Links"));
            add(QStringLiteral("link"), QStringLiteral("edit-link"),
                es ? QStringLiteral("Copiar enlace (privado)") : QStringLiteral("Copy link (private)"));
            add(QStringLiteral("share"), QStringLiteral("document-share"),
                es ? QStringLiteral("Compartir con cualquiera que tenga el enlace…") : QStringLiteral("Share with anyone who has the link…"));
            target = menu;
        }
        add(QStringLiteral("show"), QStringLiteral("cloudtray"), es ? QStringLiteral("Abrir en CloudTray") : QStringLiteral("Open in CloudTray"));
        return {menu->menuAction()};
    }

private:
    // The per-user install (install.sh) wins; otherwise the one of a distribution package.
    static QString program()
    {
        const QString local = QDir::homePath() + QStringLiteral("/.local/bin/cloudtray");
        if (QFileInfo(local).isExecutable()) {
            return local;
        }
        const QString found = QStandardPaths::findExecutable(QStringLiteral("cloudtray"));
        return found.isEmpty() ? QStringLiteral("/usr/bin/cloudtray") : found;
    }

    // The language chosen in the panel, or the system's.
    static bool spanish(const QJsonObject &state)
    {
        const QString chosen = state.value(QStringLiteral("language")).toString();
        return chosen.isEmpty() ? QLocale().language() == QLocale::Spanish : chosen == QStringLiteral("es");
    }

    static bool canBackUp(const QString &folder, const QJsonObject &state)
    {
        if (!QFileInfo(folder).isDir() || !folder.startsWith(QDir::homePath() + QLatin1Char('/'))) {
            return false;
        }
        for (const char *key : {"mounts", "syncs"}) {
            const QJsonArray drives = state.value(QLatin1String(key)).toArray();
            for (const QJsonValue &v : drives) {
                const QString local = QDir::cleanPath(v.toObject().value(QStringLiteral("local")).toString());
                for (const QString &cloud : {local, local + QStringLiteral("-offline")}) {
                    // neither inside a cloud folder nor containing one
                    if (folder == cloud || folder.startsWith(cloud + QLatin1Char('/')) || cloud.startsWith(folder + QLatin1Char('/'))) {
                        return false;
                    }
                }
            }
        }
        return true;
    }

    QList<QAction *> backupMenu(const QString &folder, const QJsonObject &state, QWidget *parentWidget)
    {
        bool done = false;
        const QJsonArray backups = state.value(QStringLiteral("backups")).toArray();
        for (const QJsonValue &b : backups) {
            done = done || b.toObject().value(QStringLiteral("path")).toString() == folder;
        }
        const bool es = spanish(state);
        auto *menu = new QMenu(QStringLiteral("CloudTray"), parentWidget);
        menu->setIcon(QIcon::fromTheme(QStringLiteral("cloudtray")));
        const QString text = done ? (es ? QStringLiteral("Respaldar ahora") : QStringLiteral("Back up now"))
                                  : (es ? QStringLiteral("Respaldar esta carpeta…") : QStringLiteral("Make a backup…"));
        QAction *a = menu->addAction(QIcon::fromTheme(done ? QStringLiteral("view-refresh") : QStringLiteral("document-save")), text);
        connect(a, &QAction::triggered, this, [folder] {
            QProcess::startDetached(program(),
                                    {QStringLiteral("action"), QStringLiteral("backup"), folder});
        });
        return {menu->menuAction()};
    }

    static bool isGoogle(const QString &root, const QJsonArray &mounts)
    {
        for (const QJsonValue &v : mounts) {
            if (QDir::cleanPath(v.toObject().value(QStringLiteral("local")).toString()) == root) {
                return v.toObject().value(QStringLiteral("google")).toBool();
            }
        }
        return false;
    }

    static bool isInOfflineFolder(const QString &path, const QJsonArray &mounts)
    {
        for (const QJsonValue &v : mounts) {
            const QString local = QDir::cleanPath(v.toObject().value(QStringLiteral("local")).toString());
            const QJsonArray folders = v.toObject().value(QStringLiteral("offline")).toArray();
            for (const QJsonValue &f : folders) {
                if (path.startsWith(local + QLatin1Char('/') + f.toObject().value(QStringLiteral("path")).toString() + QLatin1Char('/'))) {
                    return true;
                }
            }
        }
        return false;
    }

    // True if `path` has an always-local copy that really exists.
    static bool isKeptOffline(const QString &path, const QJsonArray &mounts)
    {
        for (const QJsonValue &v : mounts) {
            const QString local = QDir::cleanPath(v.toObject().value(QStringLiteral("local")).toString());
            const QJsonArray folders = v.toObject().value(QStringLiteral("offline")).toArray();
            for (const QJsonValue &f : folders) {
                const QString folder = local + QLatin1Char('/') + f.toObject().value(QStringLiteral("path")).toString();
                if ((path == folder || path.startsWith(folder + QLatin1Char('/')))
                    && QFileInfo::exists(f.toObject().value(QStringLiteral("local")).toString() + path.mid(folder.size()))) {
                    return true;
                }
            }
        }
        return false;
    }

    // Written by the CloudTray tray: Google documents that belong to other people.
    static QStringList foreignPaths(const QJsonArray &mounts)
    {
        QStringList result;
        for (const QJsonValue &v : mounts) {
            QFile f(v.toObject().value(QStringLiteral("foreign")).toString());
            if (f.open(QIODevice::ReadOnly)) {
                for (const QJsonValue &p : QJsonDocument::fromJson(f.readAll()).array()) {
                    result << QDir::cleanPath(p.toString());
                }
            }
        }
        return result;
    }

    // The managed folder containing `path` (or equal to it), empty if none.
    static QString rootOf(const QString &path, const QJsonArray &drives)
    {
        for (const QJsonValue &v : drives) {
            const QString local = QDir::cleanPath(v.toObject().value(QStringLiteral("local")).toString());
            if (!local.isEmpty() && (path == local || path.startsWith(local + QLatin1Char('/')))) {
                return local;
            }
        }
        return {};
    }
};

K_PLUGIN_CLASS_WITH_JSON(CloudTrayMenu, "cloudtraymenu.json")

#include "cloudtray_menu.moc"
