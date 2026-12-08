// Dolphin / KDE overlay icons for CloudTray mounts.
//
// For files inside an rclone mount managed by CloudTray, shows whether the file is fully downloaded to this
// computer, partially downloaded, or only in the cloud. The data comes from rclone's VFS cache metadata
// (~/.cache/rclone/vfsMeta), which lists the exact byte ranges present, so it is correct on compressed
// filesystems too. Mount points are read from ~/.local/state/cloudtray/overlay.json.
#include <KOverlayIconPlugin>

#include <QDateTime>
#include <QDir>
#include <QDirIterator>
#include <QHash>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMutex>
#include <QMutexLocker>
#include <QTextStream>
#include <QTimer>
#include <QUrl>
#include <QVariantList>

namespace
{
struct Mount {
    QString local; // e.g. /home/user/GoogleDrive
    bool google = false; // native Google documents show up as empty Office files
    QString remote; // rclone remote name without the colon, e.g. gdrive
    QList<std::pair<QString, QString>> offline; // folder inside the mount -> its always-local copy
    QString metaDir; // resolved vfsMeta/<remote>{hash}
    qint64 resolvedAt = 0;
};

QString stateFile()
{
    QString base = qEnvironmentVariable("XDG_STATE_HOME");
    if (base.isEmpty()) {
        base = QDir::homePath() + QStringLiteral("/.local/state");
    }
    return base + QStringLiteral("/cloudtray/overlay.json");
}

void debugLog(const QString &line)
{
    const QString dir = QDir::homePath() + QStringLiteral("/.local/state/cloudtray");
    if (!QFile::exists(dir + QStringLiteral("/overlay.debug"))) {
        return;
    }
    QFile f(dir + QStringLiteral("/overlay-debug.log"));
    if (f.open(QIODevice::Append | QIODevice::Text)) {
        QTextStream(&f) << QDateTime::currentDateTime().toString(Qt::ISODate) << ' ' << line << '\n';
    }
}

QString rcloneCacheRoot()
{
    QString base = qEnvironmentVariable("XDG_CACHE_HOME");
    if (base.isEmpty()) {
        base = QDir::homePath() + QStringLiteral("/.cache");
    }
    return base + QStringLiteral("/rclone");
}
}

// Dolphin loads these plugins with QPluginLoader::instance() and casts the root object to KOverlayIconPlugin,
// so the plugin class itself must be the root object (a KPluginFactory would be silently ignored).
class CloudTrayOverlay : public KOverlayIconPlugin
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID "org.cloudtray.OverlayIconPlugin" FILE "cloudtrayoverlay.json")
public:
    explicit CloudTrayOverlay(QObject *parent = nullptr)
        : KOverlayIconPlugin(parent)
    {
        // Dolphin only asks once per item, so changes (downloads, freed space) have to be announced.
        auto *timer = new QTimer(this);
        connect(timer, &QTimer::timeout, this, &CloudTrayOverlay::refresh);
        timer->start(2000);
    }

    QStringList getOverlays(const QUrl &url) override
    {
        QMutexLocker lock(&m_mutex);
        reloadIfNeeded();
        const QStringList result = lookup(url);
        // a backed up folder is watched even before its first backup, so the badge shows up when it finishes
        if (!result.isEmpty() || (url.isLocalFile() && m_backups.contains(url.toLocalFile()))) {
            if (m_shown.size() > 3000) {
                m_shown.clear();
            }
            m_shown.insert(url, result);
        }
        debugLog(url.toString() + QStringLiteral(" -> ") + result.join(QLatin1Char(',')));
        return result;
    }

private:
    QStringList lookup(const QUrl &url)
    {
        if (url.isLocalFile()) {
            const QString path = url.toLocalFile();
            const auto backup = m_backups.constFind(path);
            if (backup != m_backups.constEnd()) {
                return QFile::exists(backup.value()) ? QStringList{QStringLiteral("cloudtray-backup")} : QStringList{};
            }
            for (Mount &m : m_mounts) {
                if (path.startsWith(m.local + QLatin1Char('/'))) {
                    const QFileInfo item(path);
                    static const QStringList office{QStringLiteral("docx"), QStringLiteral("xlsx"), QStringLiteral("pptx")};
                    if (m.google && item.isFile() && item.size() == 0 && office.contains(item.suffix().toLower())) {
                        return {QStringLiteral("cloudtray-gdoc")};
                    }
                    return overlaysFor(m, path.mid(m.local.size() + 1));
                }
            }
        }
        return {};
    }

    void refresh()
    {
        QList<std::pair<QUrl, QStringList>> changed;
        {
            QMutexLocker lock(&m_mutex);
            reloadIfNeeded();
            for (auto it = m_shown.begin(); it != m_shown.end(); ++it) {
                const QStringList now = lookup(it.key());
                if (now != it.value()) {
                    it.value() = now;
                    changed.append({it.key(), now});
                }
            }
        }
        for (const auto &c : changed) {
            Q_EMIT overlaysChanged(c.first, c.second);
        }
    }

    QStringList overlaysFor(Mount &m, const QString &rel)
    {
        // Kept offline: only if the copy really has it (Google documents and pending files are not there).
        for (const auto &[folder, copy] : std::as_const(m.offline)) {
            if (rel == folder || rel.startsWith(folder + QLatin1Char('/'))) {
                if (QFileInfo::exists(copy + rel.mid(folder.size()))) {
                    return {QStringLiteral("cloudtray-offline")};
                }
            }
        }
        const QString dir = metaDirFor(m);
        if (!dir.isEmpty()) {
            const QString metaPath = dir + QLatin1Char('/') + rel;
            // rclone can write the metadata of a freed file again from memory, so the data itself must exist.
            const QString dataPath = rcloneCacheRoot() + QStringLiteral("/vfs/") + QFileInfo(dir).fileName() + QLatin1Char('/') + rel;
            const QFileInfo info(dataPath);
            if (info.isDir()) {
                QDirIterator files(dataPath, QDir::Files | QDir::Hidden, QDirIterator::Subdirectories);
                while (files.hasNext()) {
                    const QString file = files.next();
                    if (downloaded(dir + QLatin1Char('/') + rel + file.mid(dataPath.size())) != Content::None) {
                        return {QStringLiteral("cloudtray-partial")};
                    }
                }
                return {QStringLiteral("cloudtray-cloud")};
            }
            const Content content = info.exists() ? downloaded(metaPath) : Content::None;
            if (content != Content::None) {
                return {content == Content::All ? QStringLiteral("cloudtray-local") : QStringLiteral("cloudtray-partial")};
            }
        }
        // Nothing downloaded: a file is cloud-only, a folder has nothing inside on this computer.
        // (A folder cannot be called "complete" without listing the whole cloud, which would hit the network.)
        return {QStringLiteral("cloudtray-cloud")};
    }

    enum class Content { None, Some, All };

    // How much of a file is in the cache, according to its rclone metadata.
    static Content downloaded(const QString &metaPath)
    {
        QFile f(metaPath);
        if (!f.open(QIODevice::ReadOnly)) {
            return Content::None;
        }
        const QJsonObject o = QJsonDocument::fromJson(f.readAll()).object();
        const qint64 size = o.value(QStringLiteral("Size")).toVariant().toLongLong();
        qint64 have = 0;
        const QJsonArray ranges = o.value(QStringLiteral("Rs")).toArray();
        for (const QJsonValue &r : ranges) {
            have += r.toObject().value(QStringLiteral("Size")).toVariant().toLongLong();
        }
        if (have >= size) {
            return Content::All;
        }
        // File managers read the start of a file to identify it: that is not a download.
        constexpr qint64 peek = 256 * 1024;
        return have > peek ? Content::Some : Content::None;
    }

    QString metaDirFor(Mount &m)
    {
        const qint64 now = QDateTime::currentSecsSinceEpoch();
        if (m.metaDir.isEmpty() || now - m.resolvedAt > 10) {
            const QDir root(rcloneCacheRoot() + QStringLiteral("/vfsMeta"));
            const QStringList hits = root.entryList({m.remote + QStringLiteral("{*"), m.remote}, QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name | QDir::Reversed);
            m.metaDir = hits.isEmpty() ? QString() : root.filePath(hits.first());
            m.resolvedAt = now;
        }
        return m.metaDir;
    }

    void reloadIfNeeded()
    {
        const qint64 now = QDateTime::currentSecsSinceEpoch();
        if (now - m_checkedAt < 3) {
            return;
        }
        m_checkedAt = now;
        const QFileInfo info(stateFile());
        const QDateTime stamp = info.exists() ? info.lastModified() : QDateTime();
        if (stamp == m_stamp) {
            return;
        }
        m_stamp = stamp;
        m_mounts.clear();
        m_backups.clear();
        QFile f(stateFile());
        if (!f.open(QIODevice::ReadOnly)) {
            return;
        }
        const QJsonObject state = QJsonDocument::fromJson(f.readAll()).object();
        const QJsonArray backups = state.value(QStringLiteral("backups")).toArray();
        for (const QJsonValue &b : backups) {
            m_backups.insert(b.toObject().value(QStringLiteral("path")).toString(), b.toObject().value(QStringLiteral("done")).toString());
        }
        const QJsonArray arr = state.value(QStringLiteral("mounts")).toArray();
        for (const QJsonValue &v : arr) {
            const QJsonObject o = v.toObject();
            Mount m;
            m.local = QDir::cleanPath(o.value(QStringLiteral("local")).toString());
            m.remote = o.value(QStringLiteral("remote")).toString();
            m.google = o.value(QStringLiteral("google")).toBool();
            const QJsonArray offline = o.value(QStringLiteral("offline")).toArray();
            for (const QJsonValue &f : offline) {
                m.offline.append({f.toObject().value(QStringLiteral("path")).toString(), f.toObject().value(QStringLiteral("local")).toString()});
            }
            if (!m.local.isEmpty() && !m.remote.isEmpty()) {
                m_mounts.append(m);
            }
        }
    }

    QMutex m_mutex;
    QHash<QUrl, QStringList> m_shown;
    QList<Mount> m_mounts;
    QHash<QString, QString> m_backups; // backed up folder -> file that exists once a backup finished
    QDateTime m_stamp;
    qint64 m_checkedAt = 0;
};

#include "cloudtray_overlay.moc"
