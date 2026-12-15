// Link a stock G++ client against the ig++ build of a Qt shared library.
#include "qcustomplot.h"
#include <QApplication>
#include <QPixmap>

int main(int argc, char **argv) {
    QApplication app(argc, argv);
    QCustomPlot plot;
    auto *graph = plot.addGraph();
    graph->setData(QVector<double>{0, 1, 2}, QVector<double>{1, 4, 2});
    plot.rescaleAxes();
    plot.replot();
    if (plot.graphCount() != 1 || graph->dataCount() != 3) return 1;
    if (graph->dataMainValue(1) != 4 || !plot.yAxis->range().contains(2)) return 2;
    const auto picture = plot.toPixmap(240, 160);
    return picture.isNull() || picture.width() != 240 || picture.height() != 160;
}
