#pragma once
#include <QObject>
class Worker final : public QObject {
    Q_OBJECT
public slots:
    void compute(int sample);
signals:
    void ready(quint64 value);
};
