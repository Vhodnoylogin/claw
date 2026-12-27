#include "claw/CoatMatrix.h"
#include "claw/MorphProfiles.h"
#include <cassert>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <string>

namespace {
using namespace std::string_literals;
namespace fs = std::filesystem;

struct Inputs {
    fs::path root = fs::temp_directory_path() /
        ("claw-matrix-" + std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
    Inputs() {
        if (!fs::create_directory(root)) throw std::runtime_error("Nonempty fixture directory");
        fs::create_directory(root / "matrices");
    }
    ~Inputs() { std::error_code ec; fs::remove_all(root, ec); }
    fs::path write(const std::string& name, const std::string& xml) const {
        std::ofstream out(root / name, std::ios::binary);
        out.exceptions(std::ios::failbit | std::ios::badbit);
        out << xml;
        out.close();
        return root / name;
    }
    void part(const std::string& id, const std::string& rows) const {
        write("matrices/" + id + ".xml", "<MatrixPart schemaVersion=\"1\" name=\"" + id + "\">" + rows + "</MatrixPart>");
    }
};

std::string profiles(const std::string& refs) {
    return R"(<MorphLinkProfiles schemaVersion="2"><Defaults male="Test" female=""/>
        <Profile id="Test" family="HIMBO" version="1" sex="male" calibration="test">)" +
        refs + "</Profile></MorphLinkProfiles>";
}
}

int main() {
    const Inputs files;
    const auto first = R"(<Part name="morph-z"/>)"s;
    const auto second = R"(<Part name="morph-a"/>)"s;
    const auto row = R"(<Rule source="A" target="CLAWArmGirth" gain="0.1" cap="1"/>)"s;
    const auto other = R"(<Rule source="B" target="CLAWArmGirth" gain="-0.2" cap="1"/>)"s;
    files.part("morph-z", row);
    files.part("morph-a", other);
    files.part("morph-unselected", "<bad/>");
    claw::MorphProfileCatalog catalog;
    assert(!catalog.loadFile(files.root / "missing.xml"));
    assert(catalog.error() == "Morph family file unavailable or exceeds 1 MiB");
    assert(!catalog.loadFile(files.write("empty.xml", "")));
    assert(catalog.error() == "Expected generated ASCII family XML without entities/declarations");
    assert(!catalog.loadFile(files.write("large.xml", std::string(1024 * 1024 + 1, ' '))));
    assert(catalog.error() == "Morph family file unavailable or exceeds 1 MiB");
    auto load = [&](const std::string& refs) {
        return catalog.loadFile(files.write("MorphLinks.xml", profiles(refs)));
    };
    assert(!catalog.loadXml(profiles(first)));
    if (!load(first + second)) throw std::runtime_error(catalog.error());
    const auto& link = catalog.defaultFor(claw::Sex::male)->link;
    assert(link.rules.size() == 2 && link.rules[0].source == "A" && link.rules[1].source == "B");
    files.part("morph-a", row);
    assert(link.rules[1].source == "B"); // Published snapshots never reread a changed file.
    assert(!load(first + second)); // Duplicate edge across parts invalidates the whole catalog.
    assert(!catalog.valid() && !catalog.find("Test") && !catalog.defaultFor(claw::Sex::male));
    files.part("morph-a", R"(<Rule source="B" target="CLAWArmGirth" gain="0.1" cap="0.5"/>)");
    assert(!load(first + second));
    for (const auto& ref : {""s, first + first, row, first + row, R"(<Part name="morph-missing"/>)"s,
            R"(<Part name="morph-../bad"/>)"s, R"(<Part name="morph-z" file="other"/>)"s,
            R"(<Part name="coat-z"/>)"s, R"(<Part name="morph-z"><Part name="morph-a"/></Part>)"s})
        assert(!load(ref));
    for (const auto& broken : {""s, second, "<bad/>"s, "<Rule />"s, "<!DOCTYPE x>"s,
            row + std::string(1024 * 1024, ' ')})
    {
        files.part("morph-a", broken);
        assert(!load(first + second));
    }
    files.write("matrices/morph-a.xml", R"(<MatrixPart schemaVersion="1" name="morph-z">)" + row + "</MatrixPart>");
    assert(!load(second));
    std::string rows;
    for (unsigned i = 0; i < 256; ++i)
        rows += "<Rule source=\"X" + std::to_string(i) + "\" target=\"CLAWArmGirth\" gain=\"0.1\" cap=\"1\"/>";
    files.part("morph-a", rows);
    assert(load(second) && !load(first + second));

    using claw::appearance::CoatMatrix;
    files.part("coat-a", R"(<Rule source="skin.red" target="coat.red" gain="0.75" cap="1"/>)");
    files.part("coat-b", R"(<Rule source="hair.red" target="coat.red" gain="0.25" cap="1"/>)");
    const auto coat = files.write("CoatMatrix.xml",
        R"(<CoatMatrix schemaVersion="2"><Part name="coat-a"/><Part name="coat-b"/></CoatMatrix>)");
    const auto matrix = CoatMatrix::loadFile(coat);
    claw::appearance::Colours colours{};
    colours.hasSkin = colours.hasHair = true;
    colours.skin[0] = 1.F;
    files.part("coat-b", R"(<Rule source="skin.red" target="coat.red" gain="0.25" cap="1"/>)");
    assert(matrix.evaluate(colours, 0).at("coat.red") == .75F);
    try { (void)CoatMatrix::loadFile(coat); assert(false); }
    catch (const std::invalid_argument&) {}
    files.part("coat-b", R"(<Rule source="hair.red" target="coat.red" gain="0.25" cap="1"/>)"s + std::string(65300, ' '));
    try { (void)CoatMatrix::loadFile(coat); assert(false); }
    catch (const std::invalid_argument&) {}
}
