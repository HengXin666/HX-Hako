// Shooter: walks the shots the QML root lists (root.shotList()), lets each settle, then saves a window grab
// as PNG. With real data (no HAKO_FIXTURES) it first waits until root.shotReady() (no hako command in
// flight), polling every 200 ms for at most 90 s per shot. Same scheme as the HX-UI-Qt gallery shooter.
#pragma once

#include <QObject>
#include <QString>
#include <QVariantList>
#include <QVariantMap>

class QQuickWindow;

class Shooter : public QObject {
    Q_OBJECT
public:
    Shooter(QQuickWindow *window, QString dir, QObject *parent = nullptr);
    void start();

signals:
    void finished(int failures);

private:
    void next();
    void waitReady(const QVariantMap &shot, int waited);
    void grab(const QVariantMap &shot);
    QQuickWindow *window_;
    QString dir_;
    QVariantList shots_;
    int index_ = 0;
    int failures_ = 0;
    bool fixtures_ = false;
};
