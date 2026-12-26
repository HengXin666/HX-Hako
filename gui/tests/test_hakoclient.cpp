// HakoClient: output parsing (JSON, error objects, garbage, exit codes), fixture mode and program lookup.
#include "hakoclient.h"

#include <QSignalSpy>
#include <QTest>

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
};

QTEST_GUILESS_MAIN(TestHakoClient)
#include "test_hakoclient.moc"
