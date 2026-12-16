#pragma once
// Every channel includes this same guarded header first, with or without PCH.
#include <QColor>
#include <QPointF>
#include <QSharedPointer>
#include <QString>
#include <QVector>
#ifdef HAVE_QCUSTOMPLOT
#include <qcustomplot.h>
#endif
#include <Eigen/Core>
#include <algorithm>
#include <array>
#include <memory>
#include <optional>
#include <tuple>
#include <type_traits>
#include <utility>
#include <variant>
