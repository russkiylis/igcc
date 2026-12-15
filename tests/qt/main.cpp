#include <QCoreApplication>
#include <QObject>
#include <QString>
#include <QVariant>
class Meter final : public QObject {
    Q_OBJECT
    Q_PROPERTY(int value READ value NOTIFY valueChanged)
public:
    int value() const { return m_value; }
    void update(int v) {
        m_value = v;
        emit valueChanged(v);
    }
signals:
    void valueChanged(int);
private:
    int m_value = 0;
};
int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    Meter meter;
    int received = 0;
    QObject::connect(&meter, &Meter::valueChanged, [&](int v) { received = v; });
    meter.update(42);
    return !(received == 42 && meter.property("value").toInt() == 42);
}
#include "main.moc"
