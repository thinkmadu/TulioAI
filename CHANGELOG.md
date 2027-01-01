# Changelog

## [0.4.0](https://github.com/thinkmadu/TulioAI/compare/v0.3.0...v0.4.0) (2027-01-01)


### Features

* agrupar o erro por nota e reconhecer pedido de esclarecimento ([#74](https://github.com/thinkmadu/TulioAI/issues/74)) ([e4a45aa](https://github.com/thinkmadu/TulioAI/commit/e4a45aa953ac19482df968e334ce2595961f9a77))


### Bug Fixes

* reconhecer citação com colchetes duplos ou sem o nome do arquivo ([#77](https://github.com/thinkmadu/TulioAI/issues/77)) ([432efdc](https://github.com/thinkmadu/TulioAI/commit/432efdcc39ff79c4dfe0debb5b9d57abb25dccf0))

## [0.3.0](https://github.com/thinkmadu/TulioAI/compare/v0.2.1...v0.3.0) (2026-12-26)


### Features

* avaliar o RagService real com evidência por trecho e registro da rodada ([#56](https://github.com/thinkmadu/TulioAI/issues/56)) ([42a1ce4](https://github.com/thinkmadu/TulioAI/commit/42a1ce482cdd1eea7698e958d9466620060f3ff0))
* baixar o limiar padrão de abstenção para 0,64 ([#68](https://github.com/thinkmadu/TulioAI/issues/68)) ([0b33239](https://github.com/thinkmadu/TulioAI/commit/0b332397f90155236c1a174018554a4b7bffd2cd))
* comparar rodadas com veredito, incerteza e relatório ([#60](https://github.com/thinkmadu/TulioAI/issues/60)) ([2859d84](https://github.com/thinkmadu/TulioAI/commit/2859d84fb654b1b06af34544305f615dde9b78fc))
* conferir se as notas sustentam a resposta, com juiz local calibrado ([#65](https://github.com/thinkmadu/TulioAI/issues/65)) ([ea42376](https://github.com/thinkmadu/TulioAI/commit/ea42376fcd85fc5a5d5bc23f872dd162fad3f156))
* contar a correção de premissa falsa como acerto e remedir rodadas antigas ([#73](https://github.com/thinkmadu/TulioAI/issues/73)) ([4abdb93](https://github.com/thinkmadu/TulioAI/commit/4abdb9383d7f00900d8a59d2b3b4030e8da1dd2f))
* medir citações, recusa do modelo e repetições na avaliação ([#64](https://github.com/thinkmadu/TulioAI/issues/64)) ([8500b33](https://github.com/thinkmadu/TulioAI/commit/8500b332bf9cfe3f14fe5bfcc59cba2234644968))


### Bug Fixes

* conferir a pasta antes de reconstruir o índice e tirar o registro do stdout ([#67](https://github.com/thinkmadu/TulioAI/issues/67)) ([8f33dc9](https://github.com/thinkmadu/TulioAI/commit/8f33dc9f7dd1c7108e5cc0002de8e1c5a424b0f1))
* trocar a citação por número pelo nome da nota ([#72](https://github.com/thinkmadu/TulioAI/issues/72)) ([e4805dc](https://github.com/thinkmadu/TulioAI/commit/e4805dc9623d27d473cd08b6eacea530e64b9069))


### Documentation

* atualiza a versão nos READMEs para v0.2.1 ([#61](https://github.com/thinkmadu/TulioAI/issues/61)) ([2629114](https://github.com/thinkmadu/TulioAI/commit/262911406ac34904f77bc11920c942a64a3f501d))
* mantém a versão dos READMEs em dia e corrige o aviso do site ([#62](https://github.com/thinkmadu/TulioAI/issues/62)) ([27a73b5](https://github.com/thinkmadu/TulioAI/commit/27a73b5122a9e0fb5dc594157e543ee1eed13b70))
* publicar a medição da v0.3.0 ([#75](https://github.com/thinkmadu/TulioAI/issues/75)) ([36ff6b8](https://github.com/thinkmadu/TulioAI/commit/36ff6b8010c79fdeb3f1a6afdb29d52578cfcad7))
* publicar a primeira medição completa do sistema ([#66](https://github.com/thinkmadu/TulioAI/issues/66)) ([e2e0c85](https://github.com/thinkmadu/TulioAI/commit/e2e0c85add0bc67006d97904755b780f379529cd))

## [0.2.1](https://github.com/thinkmadu/TulioAI/compare/v0.2.0...v0.2.1) (2026-12-25)


### Bug Fixes

* corrigir sessão web, troca de base, proxy do Ollama e README ([#54](https://github.com/thinkmadu/TulioAI/issues/54)) ([2597ce2](https://github.com/thinkmadu/TulioAI/commit/2597ce21424e8991e541be4ed25ed1e48038ca4e))


### Documentation

* centraliza o título do README de avaliação ([#52](https://github.com/thinkmadu/TulioAI/issues/52)) ([88fc3cf](https://github.com/thinkmadu/TulioAI/commit/88fc3cfbfed95d2b75ffcd5942f265a660961eb0)), closes [#51](https://github.com/thinkmadu/TulioAI/issues/51)
* propor specs da revisão ativa e da avaliação ([#55](https://github.com/thinkmadu/TulioAI/issues/55)) ([5aaea3d](https://github.com/thinkmadu/TulioAI/commit/5aaea3dac10cf8f4e3683b74760f0fa438ecbf5b))
