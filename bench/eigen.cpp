#include <Eigen/Dense>
#include <complex>

using Matrix = Eigen::MatrixXcd;

Matrix covariance(const Matrix& data) {
    Matrix centered = data.colwise() - data.rowwise().mean();
    return (centered * centered.adjoint()) / double(data.cols());
}
