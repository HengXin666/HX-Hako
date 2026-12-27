#include "shooter.h"

#include <QDir>
#include <QImage>
#include <QQuickWindow>
#include <QTimer>
#include <QVariantMap>

namespace {
constexpr int kPollMs = 200;
constexpr int kMaxWaitMs = 90000;
}

Shooter::Shooter(QQuickWindow *window, QString dir, QObject *parent)
    : QObject(parent), window_(window), dir_(std::move(dir)),
      fixtures_(!qEnvironmentVariableIsEmpty("HAKO_FIXTURES")) {}

void Shooter::start() {
    QDir().mkpath(dir_);
    QVariant list;
    QMetaObject::invokeMethod(window_, "shotList", Q_RETURN_ARG(QVariant, list));
    shots_ = list.toList();
    // let the first frame, fonts and images land
    QTimer::singleShot(800, this, &Shooter::next);
}

void Shooter::next() {
    if (index_ >= shots_.size()) {
        qInfo("[shooter] %d shots, %d failed", int(shots_.size()), failures_);
        emit finished(failures_);
        return;
    }
    const QVariantMap shot = shots_.at(index_).toMap();
    QMetaObject::invokeMethod(window_, "prepareShot", Q_ARG(QVariant, shot));
    if (fixtures_)
        QTimer::singleShot(shot.value(QStringLiteral("wait"), 450).toInt(), this, [this, shot] { grab(shot); });
    else
        QTimer::singleShot(200, this, [this, shot] { waitReady(shot, 200); });
}

void Shooter::waitReady(const QVariantMap &shot, int waited) {
    QVariant ready;
    QMetaObject::invokeMethod(window_, "shotReady", Q_RETURN_ARG(QVariant, ready));
    if (!ready.toBool() && waited < kMaxWaitMs) {
        QTimer::singleShot(kPollMs, this, [this, shot, waited] { waitReady(shot, waited + kPollMs); });
        return;
    }
    if (!ready.toBool())
        qWarning("[shooter] %s: still loading after %d s, shooting anyway", qPrintable(shot.value(QStringLiteral("file")).toString()), kMaxWaitMs / 1000);
    // let the data that just landed lay out and paint
    QTimer::singleShot(shot.value(QStringLiteral("wait"), 450).toInt(), this, [this, shot] { grab(shot); });
}

void Shooter::grab(const QVariantMap &shot) {
    const QImage img = window_->grabWindow();
    const QString path = dir_ + QLatin1Char('/') + shot.value(QStringLiteral("file")).toString() + QStringLiteral(".png");
    if (img.isNull() || !img.save(path)) {
        ++failures_;
        qWarning("[shooter] failed: %s", qPrintable(path));
    } else {
        qInfo("[shooter] %s", qPrintable(path));
    }
    QMetaObject::invokeMethod(window_, "finishShot", Q_ARG(QVariant, shot));
    ++index_;
    QTimer::singleShot(60, this, &Shooter::next);
}
