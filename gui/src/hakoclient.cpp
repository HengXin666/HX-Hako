#include "hakoclient.h"

#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QStandardPaths>
#include <QTimer>

#include <memory>

HakoClient::HakoClient(QObject *parent) : QObject(parent) {
    const auto env = QProcessEnvironment::systemEnvironment();
    fixtures_ = env.value(QStringLiteral("HAKO_FIXTURES"));
    program_ = resolveProgram(env, QCoreApplication::applicationDirPath());
}

QString HakoClient::programText() const {
    if (fixtureMode())
        return QStringLiteral("样例数据 ") + fixtures_;
    return (QStringList{program_.exe} + program_.prefix).join(QLatin1Char(' '));
}

HakoClient::Program HakoClient::resolveProgram(const QProcessEnvironment &env, const QString &appDir) {
    Program p;
    p.env = env;
    p.env.insert(QStringLiteral("PYTHONUNBUFFERED"), QStringLiteral("1"));
    // inside the AppImage: the mount's library paths must not leak into python3, git and pacman
    if (env.contains(QStringLiteral("APPIMAGE")))
        for (const char *k : {"LD_LIBRARY_PATH", "QT_PLUGIN_PATH", "QML_IMPORT_PATH", "QML2_IMPORT_PATH"})
            p.env.remove(QString::fromLatin1(k));
    const QString bin = env.value(QStringLiteral("HAKO_BIN"));
    if (!bin.isEmpty()) {
        p.exe = bin;
        return p;
    }
    const QStringList dirs = env.value(QStringLiteral("PATH")).split(QLatin1Char(':'), Qt::SkipEmptyParts);
    const QString onPath = dirs.isEmpty() ? QString() : QStandardPaths::findExecutable(QStringLiteral("hako"), dirs);
    if (!onPath.isEmpty()) {
        p.exe = onPath;
        return p;
    }
    // bundled package: AppImage usr/bin/../share/hx-hako, or the source tree in a dev build
    QString py = QDir(appDir).absoluteFilePath(QStringLiteral("../share/hx-hako"));
#ifdef HAKO_SOURCE_PY
    if (!QFileInfo::exists(py + QStringLiteral("/hako/__main__.py")))
        py = QStringLiteral(HAKO_SOURCE_PY);
#endif
    const QString old = env.value(QStringLiteral("PYTHONPATH"));
    p.env.insert(QStringLiteral("PYTHONPATH"), old.isEmpty() ? QDir::cleanPath(py) : QDir::cleanPath(py) + QLatin1Char(':') + old);
    p.exe = QStringLiteral("python3");
    p.prefix = {QStringLiteral("-m"), QStringLiteral("hako")};
    return p;
}

QVariant HakoClient::parseOutput(const QByteArray &out, int exitCode, QString *error, const QByteArray &errTail) {
    const QByteArray body = out.trimmed();
    const QString tail = QString::fromUtf8(errTail.trimmed().right(400));
    if (body.isEmpty()) {
        *error = exitCode ? QStringLiteral("hako 退出码 %1, 没有输出").arg(exitCode) : QStringLiteral("hako 没有输出");
        if (!tail.isEmpty())
            *error += QStringLiteral(": ") + tail;
        return {};
    }
    QJsonParseError pe;
    const QJsonDocument doc = QJsonDocument::fromJson(body, &pe);
    if (pe.error != QJsonParseError::NoError) {
        *error = QStringLiteral("hako 的输出不是 JSON (%1): %2").arg(pe.errorString(), QString::fromUtf8(body.left(200)));
        return {};
    }
    if (doc.isObject() && doc.object().contains(QStringLiteral("error"))) {
        const QJsonObject o = doc.object();
        *error = o.value(QStringLiteral("error")).toString();
        if (error->isEmpty())
            *error = QStringLiteral("hako 报错");
        return {};
    }
    if (exitCode != 0) {
        *error = QStringLiteral("hako 退出码 %1").arg(exitCode);
        if (!tail.isEmpty())
            *error += QStringLiteral(": ") + tail;
        return {};
    }
    error->clear();
    return doc.toVariant();
}

int HakoClient::run(const QString &cmd, const QStringList &args) {
    const int id = nextId_++;
    if (fixtureMode()) {
        ++pendingFixtures_;
        emit runningChanged();
        QTimer::singleShot(0, this, [this, id, cmd, args] { runFixture(id, cmd, args); });
        return id;
    }
    auto *proc = new QProcess(this);
    proc->setProcessEnvironment(program_.env);
    procs_.insert(id, proc);
    emit runningChanged();
    auto errBuf = std::make_shared<QByteArray>();
    connect(proc, &QProcess::readyReadStandardError, this, [this, id, proc, errBuf] {
        const QByteArray chunk = proc->readAllStandardError();
        errBuf->append(chunk);
        for (const QByteArray &line : chunk.split('\n'))
            if (!line.trimmed().isEmpty())
                emit output(id, QString::fromUtf8(line));
    });
    connect(proc, &QProcess::finished, this, [this, id, cmd, args, proc, errBuf](int code, QProcess::ExitStatus st) {
        procs_.remove(id);
        QString err;
        const QVariant json = st == QProcess::CrashExit
                                  ? QVariant()
                                  : parseOutput(proc->readAllStandardOutput(), code, &err, *errBuf);
        if (st == QProcess::CrashExit)
            err = QStringLiteral("hako 异常退出");
        proc->deleteLater();
        emit runningChanged();
        if (err.isEmpty())
            emit finished(id, cmd, args, json);
        else
            emit failed(id, cmd, args, err);
    });
    connect(proc, &QProcess::errorOccurred, this, [this, id, cmd, args, proc](QProcess::ProcessError e) {
        if (e != QProcess::FailedToStart)
            return;
        procs_.remove(id);
        proc->deleteLater();
        emit runningChanged();
        emit failed(id, cmd, args, QStringLiteral("找不到 hako: %1 (可设置 HAKO_BIN)").arg(program_.exe));
    });
    proc->start(program_.exe, program_.prefix + QStringList{cmd} + args + QStringList{QStringLiteral("--json")});
    return id;
}

void HakoClient::runFixture(int id, const QString &cmd, const QStringList &args) {
    --pendingFixtures_;
    emit runningChanged();
    QString name = cmd;
    // a fixture per variant when present: capture-dry-run.json, else capture.json
    const auto has = [this](const QString &n) { return QFile::exists(fixtures_ + QLatin1Char('/') + n + QStringLiteral(".json")); };
    if (args.contains(QStringLiteral("--dry-run")) && has(cmd + QStringLiteral("-dry-run")))
        name = cmd + QStringLiteral("-dry-run");
    // show --file a/kdeglobals: show-file-kdeglobals.json when present, else show-file.json
    const qsizetype fi = args.indexOf(QStringLiteral("--file"));
    if (fi >= 0) {
        const QString base = fi + 1 < args.size() ? QFileInfo(args.at(fi + 1)).completeBaseName() : QString();
        const QString variant = cmd + QStringLiteral("-file-") + base;
        name = !base.isEmpty() && has(variant) ? variant : cmd + QStringLiteral("-file");
    }
    QFile f(fixtures_ + QLatin1Char('/') + name + QStringLiteral(".json"));
    if (!f.open(QIODevice::ReadOnly)) {
        emit failed(id, cmd, args, QStringLiteral("没有样例数据: %1").arg(f.fileName()));
        return;
    }
    QString err;
    const QVariant json = parseOutput(f.readAll(), 0, &err);
    if (err.isEmpty())
        emit finished(id, cmd, args, json);
    else
        emit failed(id, cmd, args, err);
}
