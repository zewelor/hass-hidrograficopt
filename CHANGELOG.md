# Changelog

## [2.0.0](https://github.com/zewelor/hass-hidrograficopt/compare/v1.0.4...v2.0.0) (2027-01-01)


### ⚠ BREAKING CHANGES

* Existing entries can no longer be reconfigured to use another station.
* The integration no longer offers a polling interval setting. Existing saved intervals still apply.
* Height sensors stop generating long-term statistics and default icons are no longer exposed as state attributes.

### Features

* support configurable tide height units and dynamic icons ([8679fe2](https://github.com/zewelor/hass-hidrograficopt/commit/8679fe23b7b1cebf70ff02f9e2fb0eb91bd07fc3))


### Bug Fixes

* advance tide predictions between API polls ([9017f79](https://github.com/zewelor/hass-hidrograficopt/commit/9017f791f4bcd09d5c188228e7e2dec9e50669f3))
* **api:** distinguish corrupt forecasts from moon-only responses ([56745c7](https://github.com/zewelor/hass-hidrograficopt/commit/56745c7c6aedd47830d03ce0be75becc77685000))
* **api:** reject malformed tide predictions and station records ([bc77349](https://github.com/zewelor/hass-hidrograficopt/commit/bc77349385b334724436fe1b636519cd1d503c0e))
* **diagnostics:** redact station details and handle missing runtime data ([f616a6c](https://github.com/zewelor/hass-hidrograficopt/commit/f616a6c8133f1f7300b85f51a579faa5d101b43b))
* **gitignore:** track new hidrograficopt integration files ([69b3791](https://github.com/zewelor/hass-hidrograficopt/commit/69b3791ec9bce16f9c90e90b4ada020395550524))
* preserve legacy stations and report invalid settings ([ddb922b](https://github.com/zewelor/hass-hidrograficopt/commit/ddb922be44f3231b24ae0fcc5ac3e9cc365b21ac))
* report tide refresh failures across loaded stations ([cdd59ee](https://github.com/zewelor/hass-hidrograficopt/commit/cdd59eeebeb9b0626bd0c991c07b237fc6303e26))


### Code Refactoring

* keep each station tied to its config entry ([1ac3ca9](https://github.com/zewelor/hass-hidrograficopt/commit/1ac3ca932c3f7f950553611891d6ddff0aefd47e))
* retire the custom polling interval option ([b45e47d](https://github.com/zewelor/hass-hidrograficopt/commit/b45e47d8d79fc7792b3b32e6a40ed358dbf8b246))

## [1.0.4](https://github.com/zewelor/hass-hidrograficopt/compare/v1.0.3...v1.0.4) (2026-07-11)


### Bug Fixes

* interpret HMAPI tide times as UTC ([#107](https://github.com/zewelor/hass-hidrograficopt/issues/107)) ([1e97ac4](https://github.com/zewelor/hass-hidrograficopt/commit/1e97ac4a3490ccf8059859ef232dfce42959bf03))

## [1.0.3](https://github.com/zewelor/hass-hidrograficopt/compare/v1.0.2...v1.0.3) (2026-06-08)

### Bug Fixes

- **ci:** sync Home Assistant release train ([#96](https://github.com/zewelor/hass-hidrograficopt/issues/96)) ([c178207](https://github.com/zewelor/hass-hidrograficopt/commit/c178207cb4f1cd699fce351ef1adde989a75a374))

## [1.0.2](https://github.com/zewelor/hass-hidrograficopt/compare/v1.0.1...v1.0.2) (2026-05-04)

### Bug Fixes

- add script/yaml-check to templatesyncignore ([a0c06cd](https://github.com/zewelor/hass-hidrograficopt/commit/a0c06cdf18f9ce6dab4a8245c318d6c129d55562))
- add workflows permission to template-sync ([0fb66ba](https://github.com/zewelor/hass-hidrograficopt/commit/0fb66baa5a5593f2df491490d86c3fa4619bc9c2))
- update template-sync to support PAT for workflow updates ([0702434](https://github.com/zewelor/hass-hidrograficopt/commit/070243462b553f58699c32b9856f43c7b5ef607b))

## [1.0.1](https://github.com/zewelor/hass-hidrograficopt/compare/v1.0.0...v1.0.1) (2026-04-27)

### Bug Fixes

- **ci:** add actions write permission for template sync workflow ([#13](https://github.com/zewelor/hass-hidrograficopt/issues/13)) ([5844d16](https://github.com/zewelor/hass-hidrograficopt/commit/5844d16be44cc1990152a0e2842126d31e35cf26))
