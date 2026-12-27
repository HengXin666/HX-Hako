#include "hakoclient.h"

#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QPointer>
#include <QProcess>
#include <QStandardPaths>
#include <QTimer>

#include <functional>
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
    // nobody can answer git's credential prompt from here: fail fast instead of hanging until a timeout
    if (!env.contains(QStringLiteral("GIT_TERMINAL_PROMPT")))
        p.env.insert(QStringLiteral("GIT_TERMINAL_PROMPT"), QStringLiteral("0"));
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
    // setup-venv's wrapper (with hx-git-db): started from the desktop menu, PATH often lacks ~/.local/bin
    const QString home = env.value(QStringLiteral("HOME"));
    const QString wrapper = home + QStringLiteral("/.local/bin/hako");
    if (!home.isEmpty() && QFileInfo(wrapper).isExecutable()) {
        p.exe = wrapper;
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
    // the AppImage is read-only: without a cache prefix python recompiles every module on every run
    if (!env.contains(QStringLiteral("PYTHONPYCACHEPREFIX"))) {
        const QString cacheHome = env.value(QStringLiteral("XDG_CACHE_HOME"), home.isEmpty() ? QString() : home + QStringLiteral("/.cache"));
        if (!cacheHome.isEmpty())
            p.env.insert(QStringLiteral("PYTHONPYCACHEPREFIX"), cacheHome + QStringLiteral("/hx-hako/pycache"));
    }
    p.exe = QStringLiteral("python3");
    p.prefix = {QStringLiteral("-m"), QStringLiteral("hako")};
    return p;
}

QList<QByteArray> HakoClient::takeLines(QByteArray *buf) {
    QList<QByteArray> lines;
    qsizetype start = 0;
    for (qsizetype nl = buf->indexOf('\n'); nl >= 0; nl = buf->indexOf('\n', start)) {
        lines.append(buf->mid(start, nl - start));
        start = nl + 1;
    }
    buf->remove(0, start);
    return lines;
}

bool HakoClient::parseEvent(const QByteArray &line, QVariantMap *event) {
    const QByteArray t = line.trimmed();
    if (!t.startsWith("{\"event\""))
        return false;
    QJsonParseError pe;
    const QJsonDocument doc = QJsonDocument::fromJson(t, &pe);
    if (pe.error != QJsonParseError::NoError || !doc.isObject())
        return false;
    *event = doc.object().toVariantMap();
    return true;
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
    // stdin stays closed: a child that waits on it (a prompt) must not hang the GUI's command
    proc->setStandardInputFile(QProcess::nullDevice());
    procs_.insert(id, proc);
    emit runningChanged();
    auto errBuf = std::make_shared<QByteArray>();  // non-event stderr, for error messages
    auto partial = std::make_shared<QByteArray>(); // a line split across reads
    const auto handle = [this, id, errBuf](const QByteArray &line) {
        QVariantMap ev;
        if (parseEvent(line, &ev)) {
            emit progress(id, ev);
            return;
        }
        errBuf->append(line + '\n');
        if (!line.trimmed().isEmpty())
            emit output(id, QString::fromUtf8(line));
    };
    connect(proc, &QProcess::readyReadStandardError, this, [proc, partial, handle] {
        partial->append(proc->readAllStandardError());
        for (const QByteArray &line : takeLines(partial.get()))
            handle(line);
    });
    connect(proc, &QProcess::finished, this, [this, id, cmd, args, proc, errBuf, partial, handle](int code, QProcess::ExitStatus st) {
        partial->append(proc->readAllStandardError());
        for (const QByteArray &line : takeLines(partial.get()))
            handle(line);
        if (!partial->isEmpty())
            handle(*partial);
        procs_.remove(id);
        const bool wasCancelled = cancelled_.remove(id);
        QString err;
        const QVariant json = st == QProcess::CrashExit || wasCancelled
                                  ? QVariant()
                                  : parseOutput(proc->readAllStandardOutput(), code, &err, *errBuf);
        if (st == QProcess::CrashExit)
            err = QStringLiteral("hako 异常退出");
        proc->deleteLater();
        emit runningChanged();
        if (wasCancelled)
            emit cancelled(id, cmd, args);
        else if (err.isEmpty())
            emit finished(id, cmd, args, json);
        else
            emit failed(id, cmd, args, err);
    });
    connect(proc, &QProcess::errorOccurred, this, [this, id, cmd, args, proc](QProcess::ProcessError e) {
        if (e != QProcess::FailedToStart)
            return;
        procs_.remove(id);
        cancelled_.remove(id);
        proc->deleteLater();
        emit runningChanged();
        emit failed(id, cmd, args, QStringLiteral("找不到 hako: %1 (可设置 HAKO_BIN)").arg(program_.exe));
    });
    proc->start(program_.exe, program_.prefix + QStringList{cmd} + args + QStringList{QStringLiteral("--json")});
    return id;
}

void HakoClient::cancel(int id) {
    if (fixtureMode()) {
        cancelled_.insert(id); // the replay notices at its next step
        return;
    }
    QProcess *proc = procs_.value(id);
    if (!proc || cancelled_.contains(id))
        return;
    cancelled_.insert(id);
    proc->terminate(); // hako ends its children and deletes its temp clone on SIGTERM
    QPointer<QProcess> guard(proc);
    QTimer::singleShot(3000, this, [guard] {
        if (guard && guard->state() != QProcess::NotRunning)
            guard->kill();
    });
}

QString HakoClient::fixtureName(const QString &cmd, const QStringList &args) const {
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
    return name;
}

QVariantList HakoClient::fixtureEvents(const QString &name) const {
    QVariantList out;
    if (!fixtureMode())
        return out;
    QFile f(fixtures_ + QLatin1Char('/') + name + QStringLiteral(".progress.ndjson"));
    if (!f.open(QIODevice::ReadOnly))
        return out;
    QByteArray all = f.readAll() + '\n';
    for (const QByteArray &line : takeLines(&all)) {
        QVariantMap ev;
        if (parseEvent(line, &ev))
            out.append(ev);
    }
    return out;
}

void HakoClient::runFixture(int id, const QString &cmd, const QStringList &args) {
    const QString name = fixtureName(cmd, args);
    const QVariantList events = fixtureEvents(name);
    if (events.isEmpty()) {
        finishFixture(id, cmd, args, name);
        return;
    }
    // replay the recorded events, so fixture mode shows the live progress too
    const int step = qEnvironmentVariableIntValue("HAKO_FIXTURE_STEP_MS") > 0 ? qEnvironmentVariableIntValue("HAKO_FIXTURE_STEP_MS") : 40;
    auto next = std::make_shared<std::function<void(int)>>();
    *next = [this, id, cmd, args, name, events, step, next](int i) {
        if (cancelled_.remove(id)) {
            --pendingFixtures_;
            emit runningChanged();
            emit cancelled(id, cmd, args);
            *next = nullptr; // break the self-reference
            return;
        }
        if (i >= events.size()) {
            finishFixture(id, cmd, args, name);
            *next = nullptr;
            return;
        }
        emit progress(id, events.at(i).toMap());
        QTimer::singleShot(step, this, [next, i] { if (*next) (*next)(i + 1); });
    };
    (*next)(0);
}

void HakoClient::finishFixture(int id, const QString &cmd, const QStringList &args, const QString &name) {
    --pendingFixtures_;
    cancelled_.remove(id);
    emit runningChanged();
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
