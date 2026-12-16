#include "worker.hpp"
#include "interfaces.inc"
#include <QCoreApplication>
#include <QThread>
#include <QTimer>
#include <cstdio>

void Worker::compute(int sample) {
    if (QThread::currentThread() == QCoreApplication::instance()->thread())
        qFatal("expected an independent worker thread");
    quint64 sum = 0;
#include "steps.inc"
    emit ready(sum);
}

int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    QThread thread;
    auto *worker = new Worker;
    worker->moveToThread(&thread);
    QObject::connect(&thread, &QThread::finished, worker, &QObject::deleteLater);
    QObject::connect(worker, &Worker::ready, &app, [&](quint64 result) {
        std::printf("%llu\n", static_cast<unsigned long long>(result));
        app.exit(0);
    }, Qt::QueuedConnection);
    QTimer::singleShot(10000, &app, [&] { app.exit(3); });
    thread.start();
    QMetaObject::invokeMethod(worker, "compute", Qt::QueuedConnection, Q_ARG(int, 17));
    int status = app.exec();
    thread.quit();
    thread.wait();
    return status;
}
