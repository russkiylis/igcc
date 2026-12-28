// SPDX-License-Identifier: GPL-3.0-or-later
// Check embedded resources and exercise Qt's QML machinery without a display.
#include <QCryptographicHash>
#include <QFile>
#include <QGuiApplication>
#include <QQmlComponent>
#include <QQmlEngine>
#include <QTextStream>
#include <memory>

int main(int argc, char **argv)
{
    QGuiApplication app(argc, argv);
    QQmlEngine engine;
    QTextStream out(stdout);
    const QString root = QStringLiteral(":/qt/qml/Igcc/Controls/");
    for (int i = 1; i < argc; ++i) {
        const auto name = QString::fromLatin1(argv[i]);
        QFile file(root + name);
        if (!file.open(QIODevice::ReadOnly) || !file.size())
            return 2;
        out << name << " " << QCryptographicHash::hash(file.readAll(), QCryptographicHash::Sha256).toHex() << '\n';
    }
    for (const auto &name : {QStringLiteral("Action.qml"), QStringLiteral("Button.qml")}) {
        QQmlComponent component(&engine, QUrl(QStringLiteral("qrc") + root + name));
        if (!component.isReady()) {
            QTextStream(stderr) << component.errorString();
            return 3;
        }
        std::unique_ptr<QObject> item(component.create());
        const auto test = QStringLiteral("sample");
        if (!item || !item->setProperty("text", test) || item->property("text").toString() != test)
            return 4;
        out << name << " ready\n";
    }
    return 0;
}
