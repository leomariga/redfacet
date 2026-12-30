// Times PCL on the same clouds. Usage: pcl_bench DIR (with *.bin files of float32 x y z).
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <fstream>
#include <functional>
#include <string>
#include <vector>
#include <pcl/point_types.h>
#include <pcl/point_cloud.h>
#include <pcl/filters/voxel_grid.h>
#include <pcl/filters/statistical_outlier_removal.h>
#include <pcl/filters/radius_outlier_removal.h>
#include <pcl/features/normal_3d_omp.h>
#include <pcl/segmentation/sac_segmentation.h>
#include <pcl/search/kdtree.h>

using Cloud = pcl::PointCloud<pcl::PointXYZ>;

static Cloud::Ptr load(const std::string& path) {
    std::ifstream in(path, std::ios::binary);
    Cloud::Ptr cloud(new Cloud);
    float p[3];
    while (in.read(reinterpret_cast<char*>(p), sizeof p)) cloud->push_back({p[0], p[1], p[2]});
    return cloud;
}

static void bench(const char* name, const std::function<double()>& run) {
    std::vector<double> times;
    double check = 0;
    for (int i = 0; i < 6; ++i) {
        auto start = std::chrono::steady_clock::now();
        check = run();
        std::chrono::duration<double, std::milli> ms = std::chrono::steady_clock::now() - start;
        if (i > 0) times.push_back(ms.count());
    }
    std::sort(times.begin(), times.end());
    std::printf("RESULT\t%s\tPCL\t%.3f\t%.6g\n", name, times[times.size() / 2], check);
    std::fflush(stdout);
}

int main(int, char** argv) {
    const std::string dir = argv[1];
    auto big = load(dir + "/cloud_1m.bin"), mid = load(dir + "/cloud_200k.bin"), plane = load(dir + "/plane_500k.bin");
    bench("voxel_downsample", [&] {
        pcl::VoxelGrid<pcl::PointXYZ> f;
        f.setInputCloud(big);
        f.setLeafSize(0.05f, 0.05f, 0.05f);
        Cloud out;
        f.filter(out);
        return double(out.size());
    });
    bench("normals", [&] {
        pcl::NormalEstimationOMP<pcl::PointXYZ, pcl::Normal> f(2);
        f.setInputCloud(mid);
        f.setSearchMethod(pcl::search::KdTree<pcl::PointXYZ>::Ptr(new pcl::search::KdTree<pcl::PointXYZ>));
        f.setKSearch(30);
        pcl::PointCloud<pcl::Normal> out;
        f.compute(out);
        double sum = 0;
        for (const auto& n : out) sum += std::abs(n.normal_z);
        return sum / out.size();
    });
    bench("statistical_outliers", [&] {
        pcl::StatisticalOutlierRemoval<pcl::PointXYZ> f;
        f.setInputCloud(mid);
        f.setMeanK(20);
        f.setStddevMulThresh(2.0);
        Cloud out;
        f.filter(out);
        return double(out.size());
    });
    bench("radius_outliers", [&] {
        pcl::RadiusOutlierRemoval<pcl::PointXYZ> f;
        f.setInputCloud(mid);
        f.setRadiusSearch(0.1);
        f.setMinNeighborsInRadius(16);
        Cloud out;
        f.filter(out);
        return double(out.size());
    });
    bench("ransac_plane", [&] {
        pcl::SACSegmentation<pcl::PointXYZ> s;
        s.setModelType(pcl::SACMODEL_PLANE);
        s.setMethodType(pcl::SAC_RANSAC);
        s.setMaxIterations(1000);
        s.setProbability(1.0 - 1e-12);
        s.setDistanceThreshold(0.02);
        s.setInputCloud(plane);
        pcl::PointIndices inliers;
        pcl::ModelCoefficients model;
        s.segment(inliers, model);
        return double(inliers.indices.size());
    });
}
