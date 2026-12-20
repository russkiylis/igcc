// SPDX-License-Identifier: GPL-3.0-or-later
// Independent training unit for compiler layout. No data from benchmark sources.
#include <QtCore/QAbstractListModel>
#include <QtCore/QDateTime>
#include <QtCore/QJsonObject>
#include <QtCore/QRegularExpression>
#include <QtCore/QVector>
#include <algorithm>
#include <memory>
#include <optional>
#include <ranges>
#include <variant>

namespace history {
using Payload = std::variant<int, QString, QDateTime, QJsonObject>;

template<class T>
concept Displayable = requires (T x) { QVariant::fromValue(x); };

template<Displayable T>
QString render(const T& value) {
    return QVariant::fromValue(value).toString().toUpper();
}

struct Record {
    QString title;
    Payload value;
    int weight;
};

class History : public QAbstractListModel {
    struct Storage;
    std::unique_ptr<Storage> items;
public:
    explicit History(QObject *parent);
    ~History() override;
    QVariant data(const QModelIndex& index, int role) const override;
    int rowCount(const QModelIndex& index) const override;
    void replace(QVector<Record>, const QRegularExpression&);
};

struct History::Storage {
    QVector<Record> rows;
    std::optional<QDateTime> refreshed;
};

History::History(QObject *p) : QAbstractListModel(p), items(std::make_unique<Storage>()) {}
History::~History() = default;

int History::rowCount(const QModelIndex& parent) const {
    return parent.isValid() ? 0 : items->rows.size();
}

QVariant History::data(const QModelIndex& index, int role) const {
    if (index.row() < 0 || index.row() >= items->rows.size())
        return {};
    const auto& row = items->rows.at(index.row());
    if (role == Qt::DisplayRole)
        return row.title + std::visit([](const auto& v) { return render(v); }, row.value);
    return role == Qt::UserRole ? QVariant(row.weight) : QVariant{};
}

void History::replace(QVector<Record> input, const QRegularExpression& filter) {
    QVector<Record> next;
    next.reserve(input.size());
    auto match = [&](const Record& r) { return filter.match(r.title).hasMatch(); };
    for (const auto& entry : input | std::views::filter(match))
        next.push_back(entry);
    std::ranges::stable_sort(next, std::greater{}, &Record::weight);
    beginResetModel();
    items->rows.swap(next);
    items->refreshed = QDateTime::currentDateTimeUtc();
    endResetModel();
}
}  // namespace history
