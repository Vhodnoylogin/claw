"""Stage a local-only writeback experiment in a copy of FSMP 4.1.1 sources."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path


PINS = {
    'hdtSkyrimBone.h': 'cc16fc03b746911c4e630b6a9aa4925c18c187a9a160bcc33200669d77056015',
    'hdtSkyrimBone.cpp': '9ed19cb46f15443e4c6c12163e3b8276e08e285f569a5ba24104fd6f9e5207e4',
    'hdtSkyrimSystem.cpp': '339db6e9f56d2412d201d32175936c54b452ea7d1d34f5625efcf4d5a079fd35',
}


def changes():
    return {
        'hdtSkyrimBone.h': [
            ('\n\t\tvoid readTransform', '''
		~SkyrimBone() override;
		void enableClawLocalWriteback();

		void readTransform'''),
            ('\t\tint m_forceUpdateType;', '''		int m_forceUpdateType;
		bool m_clawOwnsLocal = false;
		bool m_clawAppliedLocal = false;
		RE::NiTransform m_clawRestLocal{};
		RE::NiTransform m_clawLastLocal{};

		bool restoreClawLocal();'''),
        ],
        'hdtSkyrimBone.cpp': [
            ('\tvoid SkyrimBone::readTransform(float timeStep)\n\t{', '''	void SkyrimBone::enableClawLocalWriteback()
	{
		m_clawOwnsLocal = true;
		m_clawRestLocal = m_node->local;
	}

	SkyrimBone::~SkyrimBone()
	{
		restoreClawLocal();
	}

	bool SkyrimBone::restoreClawLocal()
	{
		if (!m_clawAppliedLocal)
			return false;
		m_clawAppliedLocal = false;
		if (m_node->local != m_clawLastLocal)
			return false;
		m_node->local = m_clawRestLocal;
		return true;
	}

	void SkyrimBone::readTransform(float timeStep)
	{
		if ((timeStep <= RESET_PHYSICS || m_rig.isStaticOrKinematicObject()) &&
		    restoreClawLocal() && m_node->parent) {
			m_node->world = m_node->parent->world * m_node->local;
		}'''),
            ('\t\tm_node->world = m_node->world;', '''		m_node->world = m_node->world;

		if (m_clawOwnsLocal && !m_rig.isStaticOrKinematicObject() && m_node->parent) {
			const auto& parent = m_node->parent->world;
			const bool localUnchanged = m_node->local == m_clawRestLocal ||
			    (m_clawAppliedLocal && m_node->local == m_clawLastLocal);
			if (localUnchanged && std::isfinite(parent.scale) && parent.scale > 1e-5f) {
				m_clawLastLocal = parent.Invert() * m_node->world;
				m_node->local = m_clawLastLocal;
				m_clawAppliedLocal = true;
			}
		}'''),
        ],
        'hdtSkyrimSystem.cpp': [
            ('\t\t\tbone->m_localToRig = boneTemplate.m_centerOfMassTransform;', r'''			std::string path = m_filePath;
			std::replace(path.begin(), path.end(), '\\', '/');
			const auto name = std::string_view(bodyName.c_str());
			const bool matches = path == "Data/SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW/CLAWMotionFemale.xml" ||
			    path == "SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW/CLAWMotionFemale.xml" ||
			    path == "data/SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW/CLAWMotionFemale.xml";
			if (matches && node->parent &&
			    ((name == "NPC L Breast P1" && node->parent->name == "NPC L PreBreast P1") ||
			     (name == "NPC R Breast P1" && node->parent->name == "NPC R PreBreast P1"))) {
				bone->enableClawLocalWriteback();
				logger::info("[CLAW breast writeback] Enabled {} in {}", bodyName.c_str(), path);
			}
			bone->m_localToRig = boneTemplate.m_centerOfMassTransform;'''),
        ],
    }


def stage(source):
    source = source.resolve(strict=True)
    if not (source / 'LICENSE').is_file():
        raise ValueError('Expected a separate licensed FSMP 4.1.1 source copy')
    outputs = {}
    for leaf, replacements in changes().items():
        file = source / 'src' / leaf
        data = file.read_bytes()
        if sha256(data).hexdigest() != PINS[leaf]:
            raise ValueError(f'Unexpected original FSMP source bytes in {file}')
        text = data.decode('utf-8').replace('\r\n', '\n')
        for original, replacement in replacements:
            if text.count(original) != 1:
                raise ValueError(f'Missing unique FSMP source anchor in {file}')
            text = text.replace(original, replacement)
        outputs[file] = text.replace('\n', '\r\n').encode('utf-8')
    for file, data in outputs.items():
        file.write_bytes(data)
    return {file.name: sha256(data).hexdigest() for file, data in outputs.items()}


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source_copy', type=Path)
    args = parser.parse_args()
    print(json.dumps(stage(args.source_copy), indent=2))
