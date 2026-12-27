// HakoClient: output parsing (JSON, error objects, garbage, exit codes), fixture mode and program lookup.
#include "hakoclient.h"

#include <QDir>
#include <QFile>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QTest>

namespace {
// A stand-in for hako: progress events on stderr (one split across two writes), the result on stdout
QString writeScript(const QTemporaryDir &dir, const QByteArray &body) {
    const QString path = dir.filePath(QStringLiteral("hako"));
    QFile f(path);
    f.open(QIODevice::WriteOnly);
    f.write("#!/bin/sh\n" + body);
    f.close();
    f.setPermissions(f.permissions() | QFileDevice::ExeOwner);
    return path;
}
} // namespace

class TestHakoClient : public QObject {
    Q_OBJECT
private slots:
    void parsesObject() {
        QString err;
        const QVariant v = HakoClient::parseOutput(R"({"ok": true, "detail": "x"})", 0, &err);
        QVERIFY(err.isEmpty());
        QCOMPARE(v.toMap().value("ok").toBool(), true);
    }
    void parsesArray() {
        QString err;
        const QVariant v = HakoClient::parseOutput("[{\"sha\": \"abc\"}]\n", 0, &err);
        QVERIFY(err.isEmpty());
        QCOMPARE(v.toList().size(), 1);
    }
    void errorObject() {
        QString err;
        const QVariant v = HakoClient::parseOutput(R"({"error": "数据仓库不存在", "code": 2})", 2, &err);
        QVERIFY(!v.isValid());
        QCOMPARE(err, QStringLiteral("数据仓库不存在"));
    }
    void notJson() {
        QString err;
        QVERIFY(!HakoClient::parseOutput("Traceback (most recent call last)", 1, &err).isValid());
        QVERIFY(err.contains("不是 JSON"));
    }
    void emptyWithStderr() {
        QString err;
        QVERIFY(!HakoClient::parseOutput("", 1, &err, "错误: 清单格式不对\n").isValid());
        QVERIFY(err.contains("退出码 1"));
        QVERIFY(err.contains("清单格式不对"));
    }
    void nonZeroWithoutError() {
        QString err;
        QVERIFY(!HakoClient::parseOutput("{\"ok\": false}", 3, &err).isValid());
        QVERIFY(err.contains("退出码 3"));
    }
    void fixtureStatus() {
        qputenv("HAKO_FIXTURES", HAKO_FIXTURE_DIR);
        HakoClient c;
        QVERIFY(c.fixtureMode());
        QSignalSpy ok(&c, &HakoClient::finished);
        const int id = c.run("status");
        QVERIFY(ok.wait(2000));
        QCOMPARE(ok.at(0).at(0).toInt(), id);
        const QVariantMap st = ok.at(0).at(3).toMap();
        QCOMPARE(st.value("tracked").toList().first().toMap().value("healthy_boots").toInt(), 2);
        QCOMPARE(st.value("last_auto").toMap().value("result").toString(), QStringLiteral("captured"));
    }
    void fixtureErrorFile() {
        qputenv("HAKO_FIXTURES", HAKO_FIXTURE_DIR);
        HakoClient c;
        QSignalSpy bad(&c, &HakoClient::failed);
        c.run("error-sample");
        QVERIFY(bad.wait(2000));
        QVERIFY(bad.at(0).at(3).toString().contains("hako init"));
    }
    void fixtureMissing() {
        qputenv("HAKO_FIXTURES", HAKO_FIXTURE_DIR);
        HakoClient c;
        QSignalSpy bad(&c, &HakoClient::failed);
        c.run("no-such-command");
        QVERIFY(bad.wait(2000));
        QVERIFY(bad.at(0).at(3).toString().contains("没有样例数据"));
    }
    void fixtureShowFile() {
        qputenv("HAKO_FIXTURES", HAKO_FIXTURE_DIR);
        HakoClient c;
        QSignalSpy ok(&c, &HakoClient::finished);
        c.run("show", {"--at", "5b81d04", "--file", "kde-look/kdeglobals"});
        c.run("show", {"--file", "vscode-user/settings.json"});
        c.run("show");
        QTRY_COMPARE_WITH_TIMEOUT(ok.size(), 3, 2000);
        QVERIFY(ok.at(0).at(3).toMap().value("text").toString().contains("[KDE]"));
        QCOMPARE(ok.at(1).at(3).toMap().value("item").toString(), QStringLiteral("vscode-user"));
        QVERIFY(ok.at(2).at(3).toMap().value("items").toList().size() > 10);
    }
    void programFromEnv() {
        QProcessEnvironment env;
        env.insert("HAKO_BIN", "/opt/hako/bin/hako");
        QCOMPARE(HakoClient::resolveProgram(env, "/x/usr/bin").exe, QStringLiteral("/opt/hako/bin/hako"));
        env.remove("HAKO_BIN");
        env.insert("PATH", "/nonexistent");
        const auto p = HakoClient::resolveProgram(env, "/x/usr/bin");
        QCOMPARE(p.prefix, QStringList({"-m", "hako"}));
        QVERIFY(p.env.value("PYTHONPATH").length() > 0);
    }
    void programPrefersVenvWrapper() {
        QTemporaryDir home;
        QDir().mkpath(home.filePath(".local/bin"));
        writeScript(home, "exit 0\n");
        QFile::rename(home.filePath("hako"), home.filePath(".local/bin/hako"));
        QProcessEnvironment env;
        env.insert("HOME", home.path());
        env.insert("PATH", "/nonexistent");
        const auto p = HakoClient::resolveProgram(env, "/x/usr/bin");
        QCOMPARE(p.exe, home.filePath(".local/bin/hako"));
        QCOMPARE(p.env.value("GIT_TERMINAL_PROMPT"), QStringLiteral("0"));
    }
    void bundledGetsPycachePrefix() {
        QProcessEnvironment env;
        env.insert("HOME", "/nonexistent-home");
        env.insert("PATH", "/nonexistent");
        const auto p = HakoClient::resolveProgram(env, "/x/usr/bin");
        QCOMPARE(p.exe, QStringLiteral("python3"));
        QCOMPARE(p.env.value("PYTHONPYCACHEPREFIX"), QStringLiteral("/nonexistent-home/.cache/hx-hako/pycache"));
    }
    void takeLinesKeepsPartial() {
        QByteArray buf = "a\nb\n{\"event\":";
        QCOMPARE(HakoClient::takeLines(&buf), QList<QByteArray>({"a", "b"}));
        QCOMPARE(buf, QByteArray("{\"event\":"));
        buf += "1}\n";
        QCOMPARE(HakoClient::takeLines(&buf), QList<QByteArray>({"{\"event\":1}"}));
        QVERIFY(buf.isEmpty());
    }
    void parseEventOnlyEvents() {
        QVariantMap ev;
        QVERIFY(HakoClient::parseEvent(R"({"event":"progress","phase":"scan","done":3,"total":9})", &ev));
        QCOMPARE(ev.value("done").toInt(), 3);
        QVERIFY(!HakoClient::parseEvent("警告: HAKO_DATA 已废弃", &ev));
        QVERIFY(!HakoClient::parseEvent(R"({"error": "x"})", &ev));
        QVERIFY(!HakoClient::parseEvent(R"({"event": broken)", &ev));
    }
    void fixtureReplaysProgress() {
        qputenv("HAKO_FIXTURES", HAKO_FIXTURE_DIR);
        qputenv("HAKO_FIXTURE_STEP_MS", "1");
        HakoClient c;
        QSignalSpy prog(&c, &HakoClient::progress);
        QSignalSpy ok(&c, &HakoClient::finished);
        const QVariantList events = c.fixtureEvents("capture-dry-run");
        QVERIFY(events.size() > 10);
        c.run("capture", {"--dry-run"});
        QVERIFY(ok.wait(5000));
        QCOMPARE(prog.size(), events.size());
        QCOMPARE(prog.first().at(1).toMap().value("phase").toString(), QStringLiteral("start"));
        QCOMPARE(prog.last().at(1).toMap().value("phase").toString(), QStringLiteral("done"));
        QCOMPARE(ok.at(0).at(3).toMap().value("base").toMap().value("source").toString(), QStringLiteral("cache"));
    }
    void fixtureCancel() {
        qputenv("HAKO_FIXTURES", HAKO_FIXTURE_DIR);
        qputenv("HAKO_FIXTURE_STEP_MS", "20");
        HakoClient c;
        QSignalSpy prog(&c, &HakoClient::progress);
        QSignalSpy gone(&c, &HakoClient::cancelled);
        QSignalSpy ok(&c, &HakoClient::finished);
        const int id = c.run("capture", {"--dry-run"});
        QVERIFY(prog.wait(2000));
        c.cancel(id);
        QVERIFY(gone.wait(2000));
        QCOMPARE(gone.at(0).at(0).toInt(), id);
        QCOMPARE(ok.size(), 0);
        QCOMPARE(c.running(), 0);
    }
    void processStreamsEventsAndResult() {
        qunsetenv("HAKO_FIXTURES");
        QTemporaryDir dir;
        const QString exe = writeScript(dir,
            "printf '{\"event\":\"progress\",\"phase\":\"start\",\"elapsed\":0}\\n' >&2\n"
            "printf '{\"event\":\"item\",\"item\":{\"id\":\"a\"},' >&2; sleep 0.2\n"
            "printf '\"done\":1,\"total\":1,\"elapsed\":0.2}\\n' >&2\n"
            "echo 'plain log line' >&2\n"
            "echo '{\"dry_run\": true, \"items\": []}'\n");
        qputenv("HAKO_BIN", exe.toLocal8Bit());
        HakoClient c;
        qunsetenv("HAKO_BIN");
        QSignalSpy prog(&c, &HakoClient::progress);
        QSignalSpy out(&c, &HakoClient::output);
        QSignalSpy ok(&c, &HakoClient::finished);
        c.run("capture", {"--dry-run"});
        QVERIFY(ok.wait(5000));
        QCOMPARE(prog.size(), 2);
        QCOMPARE(prog.at(1).at(1).toMap().value("item").toMap().value("id").toString(), QStringLiteral("a"));
        QCOMPARE(out.size(), 1);
        QCOMPARE(out.at(0).at(1).toString(), QStringLiteral("plain log line"));
        QCOMPARE(ok.at(0).at(3).toMap().value("dry_run").toBool(), true);
    }
    void processCancel() {
        qunsetenv("HAKO_FIXTURES");
        QTemporaryDir dir;
        const QString exe = writeScript(dir,
            "trap 'echo \"{\\\"error\\\": \\\"已取消\\\", \\\"code\\\": 130}\"; exit 130' TERM\n"
            "printf '{\"event\":\"progress\",\"phase\":\"start\",\"elapsed\":0}\\n' >&2\n"
            "while true; do sleep 0.05; done\n");
        qputenv("HAKO_BIN", exe.toLocal8Bit());
        HakoClient c;
        qunsetenv("HAKO_BIN");
        QSignalSpy prog(&c, &HakoClient::progress);
        QSignalSpy gone(&c, &HakoClient::cancelled);
        QSignalSpy bad(&c, &HakoClient::failed);
        const int id = c.run("capture", {"--dry-run"});
        QVERIFY(prog.wait(5000));
        c.cancel(id);
        QVERIFY(gone.wait(5000));
        QCOMPARE(bad.size(), 0);
        QCOMPARE(c.running(), 0);
    }
};

QTEST_GUILESS_MAIN(TestHakoClient)
#include "test_hakoclient.moc"
