#include <opencv2/calib3d.hpp>
#include <opencv2/core.hpp>
#include <opencv2/features2d.hpp>
#include <opencv2/flann.hpp>
#include <opencv2/imgcodecs.hpp>
#include <opencv2/imgproc.hpp>
#include <opencv2/ml.hpp>
#include <opencv2/objdetect.hpp>
#include <opencv2/photo.hpp>
#include <opencv2/stitching.hpp>
#include <opencv2/video.hpp>

#include <iostream>
#include <vector>

int main() {
    cv::setNumThreads(2);
    cv::Mat original = cv::Mat::zeros(64, 64, CV_8U);
    cv::rectangle(original, cv::Rect(16, 16, 32, 32), cv::Scalar(255), cv::FILLED);
    if (cv::countNonZero(original) != 1024) return 1;
    std::vector<unsigned char> png;
    if (!cv::imencode(".png", original, png)) return 2;
    const auto decoded = cv::imdecode(png, cv::IMREAD_GRAYSCALE);
    if (decoded.empty() || cv::norm(original, decoded, cv::NORM_INF) != 0) return 3;

    cv::Mat rotation;
    cv::Rodrigues(cv::Vec3d(0, 0, 0), rotation);
    if (cv::norm(rotation, cv::Mat::eye(3, 3, CV_64F), cv::NORM_INF) != 0) return 4;
    if (cv::ORB::create()->descriptorSize() != 32) return 5;
    const cv::Mat points = (cv::Mat_<float>(3, 2) << 0, 0, 5, 3, 12, 18);
    cv::flann::Index index(points, cv::flann::LinearIndexParams());
    cv::Mat ids, distances;
    index.knnSearch(points.row(1), ids, distances, 1);
    if (ids.at<int>(0) != 1 || distances.at<float>(0) != 0) return 6;

    if (cv::ml::KNearest::create()->isTrained() || !cv::CascadeClassifier().empty()) return 7;
    if (!cv::createTonemap() || !cv::createBackgroundSubtractorMOG2()
        || !cv::Stitcher::create()) return 8;
    std::cout << "OpenCV " << cv::getVersionString() << " PNG and module checks OK\n";
}
