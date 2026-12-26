// Shooter: walks the shots the QML root lists (root.shotList()), lets each settle, then saves a window grab
// as PNG. Same scheme as the HX-UI-Qt gallery shooter.
#pragma once

#include <QObject>
#include <QString>
#include <QVariantList>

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
    QQuickWindow *window_;
    QString dir_;
    QVariantList shots_;
    int index_ = 0;
    int failures_ = 0;
};
