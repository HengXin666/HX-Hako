// HakoClient: runs `hako <cmd> <args> --json` with QProcess and hands the parsed JSON to QML.
// The CLI's JSON (docs/cli-json.md) is the only interface; the GUI never reads the data repo.
//   main.cpp hands one to the QML root as `hako`; QML connects to finished / failed / output / progress.
//   const id = hako.run("capture", ["--dry-run"]); hako.cancel(id)
// Program lookup: $HAKO_BIN, else `hako` on PATH, else ~/.local/bin/hako (setup-venv's wrapper; a desktop
// launch often has no ~/.local/bin on PATH), else `python3 -m hako` with the bundled package
// (<exe>/../share/hx-hako) on PYTHONPATH. $HAKO_FIXTURES=<dir> reads <dir>/<cmd>.json instead of running,
// replaying <dir>/<cmd>[-dry-run].progress.ndjson as progress events first when it exists.
// stderr lines that are progress events ({"event": ...}, see cli-json.md) come out as progress(), the rest as output().
#pragma once

#include <QHash>
#include <QObject>
#include <QProcessEnvironment>
#include <QSet>
#include <QStringList>
#include <QVariant>

class QProcess;

class HakoClient : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool fixtureMode READ fixtureMode CONSTANT)
    Q_PROPERTY(int running READ running NOTIFY runningChanged)
    Q_PROPERTY(QString program READ programText CONSTANT)

public:
    struct Program {
        QString exe;
        QStringList prefix; // args before the command (e.g. -m hako)
        QProcessEnvironment env;
    };

    explicit HakoClient(QObject *parent = nullptr);

    // Starts one command; returns its id (the signals carry it back).
    Q_INVOKABLE int run(const QString &cmd, const QStringList &args = {});
    // Stops a running command (SIGTERM, SIGKILL after 3 s); cancelled() follows instead of finished/failed.
    Q_INVOKABLE void cancel(int id);
    // The progress events of a fixture, for the screenshot script (empty outside fixture mode).
    Q_INVOKABLE QVariantList fixtureEvents(const QString &name) const;

    bool fixtureMode() const { return !fixtures_.isEmpty(); }
    int running() const { return int(procs_.size()) + pendingFixtures_; }
    QString programText() const;

    // Parses one command's stdout. Returns the JSON as a QVariant, or an invalid QVariant with *error set:
    // empty output, not JSON, an {"error": ...} object, or a non-zero exit without an error object.
    static QVariant parseOutput(const QByteArray &out, int exitCode, QString *error, const QByteArray &errTail = {});
    // Where `hako` comes from, given the environment and the directory of this executable.
    static Program resolveProgram(const QProcessEnvironment &env, const QString &appDir);
    // Removes the complete lines from *buf and returns them (a chunk may end mid-line).
    static QList<QByteArray> takeLines(QByteArray *buf);
    // A progress event line ({"event": ...}) as a map; false for any other line.
    static bool parseEvent(const QByteArray &line, QVariantMap *event);

signals:
    void finished(int id, const QString &cmd, const QStringList &args, const QVariant &json);
    void failed(int id, const QString &cmd, const QStringList &args, const QString &error);
    void cancelled(int id, const QString &cmd, const QStringList &args);
    void output(int id, const QString &line); // stderr lines while a command runs (logs)
    void progress(int id, const QVariantMap &event); // {"event": "progress" | "item", ...}
    void runningChanged();

private:
    void runFixture(int id, const QString &cmd, const QStringList &args);
    void finishFixture(int id, const QString &cmd, const QStringList &args, const QString &name);
    QString fixtureName(const QString &cmd, const QStringList &args) const;
    QString fixtures_;
    Program program_;
    QHash<int, QProcess *> procs_;
    QSet<int> cancelled_;
    int pendingFixtures_ = 0;
    int nextId_ = 1;
};
