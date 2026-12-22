# Changelog

## 0.1.0 (2026-12-22)


### Features

* adicionando interfaces CLI/Streamlit e arquitetura limpa ([b0c0957](https://github.com/thinkmadu/TulioAI/commit/b0c095704c5c920fa68f5a588b93fff990e159b4))
* adicionar reranker ONNX, HardwareProfile e avaliador offline ([#41](https://github.com/thinkmadu/TulioAI/issues/41)) ([d0c3f57](https://github.com/thinkmadu/TulioAI/commit/d0c3f571a47a662e206bede4ab1df91297340174))
* implementar busca híbrida RRF, adaptadores Ollama e CLI Typer ([#40](https://github.com/thinkmadu/TulioAI/issues/40)) ([070b276](https://github.com/thinkmadu/TulioAI/commit/070b276d1ca5ec627de3f6926e57c467072c21fe))
* implementar parser de Markdown e divisão em chunks ([00a23ea](https://github.com/thinkmadu/TulioAI/commit/00a23ea6b2bb23973549351a25da920ce27ec72d)), closes [#22](https://github.com/thinkmadu/TulioAI/issues/22)
* implementar parser de Markdown e divisão em chunks ([#38](https://github.com/thinkmadu/TulioAI/issues/38)) ([367b0a8](https://github.com/thinkmadu/TulioAI/commit/367b0a81042c27aa8222bac9e4a7ba437bb31ebc)), closes [#22](https://github.com/thinkmadu/TulioAI/issues/22)
* modernizar interface Streamlit com streaming, fontes e AppTest ([#43](https://github.com/thinkmadu/TulioAI/issues/43)) ([e63087f](https://github.com/thinkmadu/TulioAI/commit/e63087faa6eade122ad4338ebf3aa449930f471e))
* substituir FAISS por SQLite com busca híbrida e indexação incremental ([11e39ad](https://github.com/thinkmadu/TulioAI/commit/11e39adeb6d82ecafa130eaaca5f41cb3bd23cd3)), closes [#23](https://github.com/thinkmadu/TulioAI/issues/23)
* substituir FAISS por SQLite com busca híbrida e indexação incremental ([#39](https://github.com/thinkmadu/TulioAI/issues/39)) ([8858279](https://github.com/thinkmadu/TulioAI/commit/885827966ccbc5730f59e7f654923f08a173849f)), closes [#23](https://github.com/thinkmadu/TulioAI/issues/23)
* validar citações de seção e persistir histórico no SQLite ([#42](https://github.com/thinkmadu/TulioAI/issues/42)) ([836043e](https://github.com/thinkmadu/TulioAI/commit/836043ee3d788d97f02e25447c72bb711d609afe))


### Bug Fixes

* calibrar min_relevance_score padrão para 0.70 ([#48](https://github.com/thinkmadu/TulioAI/issues/48)) ([77f2fb6](https://github.com/thinkmadu/TulioAI/commit/77f2fb6be749e1b5e74e69850260043761aa193f))
* **ci:** remover job codeql duplicado do Default Setup ([13aff8f](https://github.com/thinkmadu/TulioAI/commit/13aff8f345437f3b4350fc3cd387b24221b2e5ed))
* corrigindo erros ([92ccd9b](https://github.com/thinkmadu/TulioAI/commit/92ccd9b3dfa709ada5ba915d06796321a0e21580))
* corrigir achados bloqueantes da auditoria de segurança v0.2.0 ([#45](https://github.com/thinkmadu/TulioAI/issues/45)) ([21bd147](https://github.com/thinkmadu/TulioAI/commit/21bd14798a16ac4f4b9313193d115a8a53f6bf7d))
* interface do streamlit agora é funcional ([4e170bd](https://github.com/thinkmadu/TulioAI/commit/4e170bdcd3afbf791585602a69d237125efab33d))
* lê o .env e alinha README ao código ([6e09e89](https://github.com/thinkmadu/TulioAI/commit/6e09e897ba72b8dba8167477ab9d07e49376d35b))
* lê o .env e usa as mesmas variáveis nas duas interfaces ([2f3e85d](https://github.com/thinkmadu/TulioAI/commit/2f3e85dc5eff3da62ad02409eeb0520a3bd1342c))


### Documentation

* atualizando README pra refletir o as mudanças feitas no repositório ([df9f37e](https://github.com/thinkmadu/TulioAI/commit/df9f37e0d7ab13963a8c4dc198048b2e535700aa))
* clarify naming convention between TutorAI and TúlioAI ([d5fb24e](https://github.com/thinkmadu/TulioAI/commit/d5fb24e1ead71b285a412f038a667527dfeff68e))
* clarify TutorAI/TúlioAI naming convention ([ec304e2](https://github.com/thinkmadu/TulioAI/commit/ec304e25c922495268e2b58ec073947d50d7e289))
* corrige README e adiciona a licença MIT que ele citava ([fe0ee4b](https://github.com/thinkmadu/TulioAI/commit/fe0ee4b3988417cfe9d6a6ef6187691180c603b0))
* gerar documentação com Zensical e atualizar README ([b50ea2a](https://github.com/thinkmadu/TulioAI/commit/b50ea2a5931c6bbc60cfaf9fce4ed95f44bfa90a)), closes [#21](https://github.com/thinkmadu/TulioAI/issues/21)
* gerar documentação com Zensical e atualizar README ([#37](https://github.com/thinkmadu/TulioAI/issues/37)) ([01a4206](https://github.com/thinkmadu/TulioAI/commit/01a4206b01c6a736f2a43b4bac659df782b91413))
* padroniza o README e adiciona a versão em inglês ([#44](https://github.com/thinkmadu/TulioAI/issues/44)) ([b8999db](https://github.com/thinkmadu/TulioAI/commit/b8999db0a08d680df92e6c2bd32f08ff0622e074))
* registrar baseline medido no Ollama e reranker ONNX ([#19](https://github.com/thinkmadu/TulioAI/issues/19)) ([#47](https://github.com/thinkmadu/TulioAI/issues/47)) ([231295e](https://github.com/thinkmadu/TulioAI/commit/231295ec5b544301e879f41ece2f67fba7536127))
