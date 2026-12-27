// HakoClient: runs `hako <cmd> <args> --json` with QProcess and hands the parsed JSON to QML.
// The CLI's JSON (docs/cli-json.md) is the only interface; the GUI never reads the data repo.
//   main.cpp hands one to the QML root as `hako`; QML connects to finished / failed / output.
//   const id = hako.run("capture", ["--dry-run"])
// Program lookup: $HAKO_BIN, else `hako` on PATH, else `python3 -m hako` with the bundled package
// (<exe>/../share/hx-hako) on PYTHONPATH. $HAKO_FIXTURES=<dir> reads <dir>/<cmd>.json instead of running.
#pragma once

#include <QHash>
#include <QObject>
#include <QProcessEnvironment>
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

    bool fixtureMode() const { return !fixtures_.isEmpty(); }
    int running() const { return int(procs_.size()) + pendingFixtures_; }
    QString programText() const;

    // Parses one command's stdout. Returns the JSON as a QVariant, or an invalid QVariant with *error set:
    // empty output, not JSON, an {"error": ...} object, or a non-zero exit without an error object.
    static QVariant parseOutput(const QByteArray &out, int exitCode, QString *error, const QByteArray &errTail = {});
    // Where `hako` comes from, given the environment and the directory of this executable.
    static Program resolveProgram(const QProcessEnvironment &env, const QString &appDir);

signals:
    void finished(int id, const QString &cmd, const QStringList &args, const QVariant &json);
    void failed(int id, const QString &cmd, const QStringList &args, const QString &error);
    void output(int id, const QString &line); // stderr lines while a command runs (progress, logs)
    void runningChanged();

private:
    void runFixture(int id, const QString &cmd, const QStringList &args);
    QString fixtures_;
    Program program_;
    QHash<int, QProcess *> procs_;
    int pendingFixtures_ = 0;
    int nextId_ = 1;
};
