// Dolphin / KDE overlay icons for CloudTray mounts.
//
// For files inside an rclone mount managed by CloudTray, shows whether the file is fully downloaded to this
// computer, partially downloaded, or only in the cloud. The data comes from rclone's VFS cache metadata
// (~/.cache/rclone/vfsMeta), which lists the exact byte ranges present, so it is correct on compressed
// filesystems too. Mount points are read from ~/.local/state/cloudtray/overlay.json.
#include <KOverlayIconPlugin>

#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMutex>
#include <QMutexLocker>
#include <QTextStream>
#include <QUrl>
#include <QVariantList>

namespace
{
struct Mount {
    QString local; // e.g. /home/user/GoogleDrive
    QString remote; // rclone remote name without the colon, e.g. gdrive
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
    }

    QStringList getOverlays(const QUrl &url) override
    {
        QStringList result;
        if (url.isLocalFile()) {
            QMutexLocker lock(&m_mutex);
            reloadIfNeeded();
            const QString path = url.toLocalFile();
            for (Mount &m : m_mounts) {
                if (path.startsWith(m.local + QLatin1Char('/'))) {
                    result = overlaysFor(m, path.mid(m.local.size() + 1));
                    break;
                }
            }
        }
        debugLog(url.toString() + QStringLiteral(" -> ") + result.join(QLatin1Char(',')));
        return result;
    }

private:
    QStringList overlaysFor(Mount &m, const QString &rel)
    {
        const QString dir = metaDirFor(m);
        if (!dir.isEmpty()) {
            const QString metaPath = dir + QLatin1Char('/') + rel;
            const QFileInfo info(metaPath);
            if (info.isDir()) {
                // A folder that exists in the cache metadata has at least one downloaded file inside.
                return {QStringLiteral("cloudtray-partial")};
            }
            QFile f(metaPath);
            if (f.open(QIODevice::ReadOnly)) {
                const QJsonObject o = QJsonDocument::fromJson(f.readAll()).object();
                const qint64 size = o.value(QStringLiteral("Size")).toVariant().toLongLong();
                qint64 have = 0;
                const QJsonArray ranges = o.value(QStringLiteral("Rs")).toArray();
                for (const QJsonValue &r : ranges) {
                    have += r.toObject().value(QStringLiteral("Size")).toVariant().toLongLong();
                }
                return {have >= size ? QStringLiteral("cloudtray-local") : QStringLiteral("cloudtray-partial")};
            }
        }
        // Nothing downloaded: a file is cloud-only, a folder has nothing inside on this computer.
        // (A folder cannot be called "complete" without listing the whole cloud, which would hit the network.)
        return {QStringLiteral("cloudtray-cloud")};
    }

    QString metaDirFor(Mount &m)
    {
        const qint64 now = QDateTime::currentSecsSinceEpoch();
        if (m.metaDir.isEmpty() || now - m.resolvedAt > 10) {
            const QDir root(rcloneCacheRoot() + QStringLiteral("/vfsMeta"));
            const QStringList hits = root.entryList({m.remote + QStringLiteral("{*")}, QDir::Dirs | QDir::NoDotAndDotDot);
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
        QFile f(stateFile());
        if (!f.open(QIODevice::ReadOnly)) {
            return;
        }
        const QJsonArray arr = QJsonDocument::fromJson(f.readAll()).object().value(QStringLiteral("mounts")).toArray();
        for (const QJsonValue &v : arr) {
            const QJsonObject o = v.toObject();
            Mount m;
            m.local = QDir::cleanPath(o.value(QStringLiteral("local")).toString());
            m.remote = o.value(QStringLiteral("remote")).toString();
            if (!m.local.isEmpty() && !m.remote.isEmpty()) {
                m_mounts.append(m);
            }
        }
    }

    QMutex m_mutex;
    QList<Mount> m_mounts;
    QDateTime m_stamp;
    qint64 m_checkedAt = 0;
};

#include "cloudtray_overlay.moc"
