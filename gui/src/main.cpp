// hx-hako: Qt Quick GUI for HX-Hako. Options:
//   --version                print the version and quit
//   --page NAME              start on a page: overview | snapshots | browse | doctor | content | settings
//   --theme MODE             system | dark | light (default: the saved choice, else system)
//   --screenshot-dir DIR     with --screenshot-all: render every page in dark and light (plus the open
//   --screenshot-all         dialogs) to DIR/<theme>-<NN>-<name>.png, then quit. Use HAKO_FIXTURES for data.
#include "hakoclient.h"
#include "hako_version.h"
#include "shooter.h"

#include <HxUi/HxUi.h>

#include <QCommandLineParser>
#include <QGuiApplication>
#include <QIcon>
#include <QQmlApplicationEngine>
#include <QQuickWindow>

#include <cstdio>

int main(int argc, char *argv[]) {
    // --version must work without a display (CI smoke test)
    for (int i = 1; i < argc; ++i) {
        if (qstrcmp(argv[i], "--version") == 0 || qstrcmp(argv[i], "-v") == 0) {
            std::printf("hx-hako %s\n", HAKO_GUI_VERSION);
            return 0;
        }
    }

    QGuiApplication app(argc, argv);
    // before the first window: the sidebar's glass (vibrancy, Theme.translucentSidebar) needs an alpha channel
    hxui::prepareTranslucency();
    QGuiApplication::setApplicationName(QStringLiteral("hx-hako"));
    QGuiApplication::setApplicationDisplayName(QStringLiteral("HX-Hako"));
    QGuiApplication::setApplicationVersion(QStringLiteral(HAKO_GUI_VERSION));
    QGuiApplication::setOrganizationName(QStringLiteral("HXLoLi"));
    QGuiApplication::setDesktopFileName(QStringLiteral("hx-hako"));
    QGuiApplication::setWindowIcon(QIcon(QStringLiteral(":/icons/hx-hako.png")));

    QCommandLineParser cli;
    cli.addHelpOption();
    const QCommandLineOption pageOpt(QStringLiteral("page"), QStringLiteral("start page"), QStringLiteral("name"),
                                     QStringLiteral("overview"));
    const QCommandLineOption themeOpt(QStringLiteral("theme"), QStringLiteral("system, dark or light"),
                                      QStringLiteral("mode"));
    const QCommandLineOption dirOpt(QStringLiteral("screenshot-dir"), QStringLiteral("where to write shots"),
                                    QStringLiteral("dir"));
    const QCommandLineOption allOpt(QStringLiteral("screenshot-all"), QStringLiteral("shoot every page and quit"));
    cli.addOptions({pageOpt, themeOpt, dirOpt, allOpt});
    cli.process(app);

    const bool shooting = cli.isSet(allOpt) && cli.isSet(dirOpt);
    if (shooting)
        qputenv("HXUI_REDUCED_MOTION", "1"); // every Behavior lands on its end state at once

    hxui::init(app);

    HakoClient hako;
    QQmlApplicationEngine engine;
    QObject::connect(&engine, &QQmlApplicationEngine::objectCreationFailed, &app, [] { QCoreApplication::exit(1); },
                     Qt::QueuedConnection);
    engine.setInitialProperties({{QStringLiteral("startPage"), cli.value(pageOpt)},
                                 {QStringLiteral("startTheme"), cli.value(themeOpt)},
                                 {QStringLiteral("shooting"), shooting},
                                 {QStringLiteral("updateOwner"), QStringLiteral(HAKO_GH_OWNER)},
                                 {QStringLiteral("hako"), QVariant::fromValue<QObject *>(&hako)}});
    engine.loadFromModule("HxHako", "Main");
    if (engine.rootObjects().isEmpty())
        return 1;
    auto *window = qobject_cast<QQuickWindow *>(engine.rootObjects().constFirst());

    if (shooting) {
        auto *shooter = new Shooter(window, cli.value(dirOpt), &app);
        QObject::connect(shooter, &Shooter::finished, &app, [](int failures) { QCoreApplication::exit(failures ? 2 : 0); });
        shooter->start();
    }
    return app.exec();
}
