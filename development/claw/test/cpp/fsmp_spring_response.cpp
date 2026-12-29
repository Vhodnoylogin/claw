// Isolate the vertical spring response. No animation, mesh, game or FSMP hook.
#include <btBulletDynamicsCommon.h>
#include <BulletDynamics/ConstraintSolver/btGeneric6DofSpring2Constraint.h>
#include <iomanip>
#include <iostream>
#include <memory>
#include <vector>

int main()
{
    int hz, count, links;
    if (!(std::cin >> hz >> count >> links) || hz < 30 || hz > 240 || count < 2 || count > 8 ||
        links < 1 || links > 6) return 1;
    btDefaultCollisionConfiguration config;
    btCollisionDispatcher dispatcher(&config);
    btDbvtBroadphase broadphase;
    btSequentialImpulseConstraintSolver solver;
    btDiscreteDynamicsWorld world(&dispatcher, &broadphase, &solver, &config);
    world.setGravity({0, 0, -40});  // Small step load within the travel of all three assemblies.
    btSphereShape shape(0.1f);
    std::vector<std::unique_ptr<btRigidBody>> bodies;
    std::vector<std::unique_ptr<btGeneric6DofSpring2Constraint>> joints;
    for (int i = 0; i < count; ++i) {
        float mass, damping;
        if (!(std::cin >> mass >> damping) || mass < 0 || mass > 1 || damping < 0 || damping > 1) return 2;
        auto& b = *bodies.emplace_back(std::make_unique<btRigidBody>(mass, nullptr, &shape));
        b.setDamping(damping, 0);
        b.setActivationState(DISABLE_DEACTIVATION);
        world.addRigidBody(&b, 1, 0);
    }
    for (int i = 0; i < links; ++i) {
        int a, b;
        float low, high, k, damping;
        if (!(std::cin >> a >> b >> low >> high >> k >> damping) || a == b ||
            a < 0 || b < 0 || a >= count || b >= count ||
            low >= 0 || high <= 0 || k <= 0 || damping < 0) return 3;
        auto& j = *joints.emplace_back(std::make_unique<btGeneric6DofSpring2Constraint>(
            *bodies.at(a), *bodies.at(b), btTransform::getIdentity(), btTransform::getIdentity()));
        j.setLinearLowerLimit({0, 0, low});
        j.setLinearUpperLimit({0, 0, high});
        j.enableSpring(2, true);
        j.setStiffness(2, k, true);
        j.setDamping(2, damping, true);
        j.setEquilibriumPoint(2, 0);
        world.addConstraint(&j, true);
    }
    std::cout << std::setprecision(9);
    for (int frame = 0; frame < 6 * hz; ++frame) {
        world.stepSimulation(1.f / hz, 0);
        for (auto& b : bodies) if (b->getInvMass()) std::cout << b->getWorldTransform().getOrigin().z() << ' ';
        std::cout << '\n';
    }
    for (auto& j : joints) world.removeConstraint(j.get());
    for (auto& b : bodies) world.removeRigidBody(b.get());
}
