// Juntas da cabeça e do pescoço do Rémige, na ordem da Pose do rosto.
//
// Os ids e os centros saem da calibração com os servos montados: ligue o torque
// com a peça na posição 0° (olhando em frente) e leia a posição de cada servo.
// Até lá, os centros são o meio do curso de cada servo.
#pragma once

#include "servo_bus.h"

namespace servo {

//                          nome          id  sabor      centro dir  min   max
constexpr Joint kNeck     {"neck",        1, Kind::STS, 2048,  1, -35,  35};
constexpr Joint kPitch    {"head_pitch",  2, Kind::STS, 2048,  1, -40,  40};
constexpr Joint kYaw      {"head_yaw",    3, Kind::STS, 2048,  1, -60,  60};
constexpr Joint kRoll     {"head_roll",   4, Kind::SCS,  511,  1, -25,  25};
constexpr Joint kAntL     {"antenna_l",   5, Kind::SCS,  511,  1, -60,  60};
constexpr Joint kAntR     {"antenna_r",   6, Kind::SCS,  511, -1, -60,  60};

constexpr Joint kSts[] = {kNeck, kPitch, kYaw};
constexpr Joint kScs[] = {kRoll, kAntL, kAntR};

}  // namespace servo
