# Descrição com Gemini

Complemento para o leitor de tela NVDA que descreve com o Google Gemini a imagem do objeto de navegação, incluindo a transcrição literal dos textos visíveis, e mostra o resultado numa janela navegável.

Autor: Lucas Antonio Ferreira de Oliveira.

## Download e instalação

1. Abra a página de versões deste repositório (Releases) e baixe o arquivo `geminiDescriber-1.0.0.nvda-addon` da versão mais recente.
2. Abra o arquivo baixado com o NVDA em execução e confirme a instalação.
3. Reinicie o NVDA quando ele pedir.

Requisitos: NVDA 2024.1 ou posterior, conexão com a internet e uma chave da API do Gemini criada com a sua própria conta Google. O complemento não traz nenhuma chave: cada pessoa usa a sua.

## Como funciona

1. Você pressiona NVDA+Shift+G.
2. O complemento captura a imagem do objeto de navegação, apenas a parte que está visível na tela. Imagens muito grandes são reduzidas, e imagens muito pequenas são ampliadas para que o Gemini consiga lê-las.
3. A imagem é enviada diretamente à API do Gemini, junto com o prompt, que é o texto com as instruções de como descrever.
4. Quando a resposta chega, a janela com a descrição abre sozinha. Enquanto espera, o complemento fica em silêncio e só fala se houver erro.

O prompt padrão pede uma frase inicial curta dizendo o que é a imagem e, depois, uma descrição detalhada. Se houver texto na imagem, ele é transcrito por inteiro, sem resumo nem tradução, depois do título "Texto na imagem". A resposta vem em português do Brasil.

A partir do NVDA 2026.3, a captura funciona com a cortina de tela ativa nos sistemas compatíveis. Nas versões anteriores, é preciso desativar a cortina de tela antes de pedir a descrição.

## Como criar a sua chave da API do Gemini

A chave usada por este complemento é a mesma que se cria para usar o Sonarpad. Se você já criou uma chave do Gemini para o Sonarpad, pode usar essa mesma chave aqui.

Para criar uma chave nova, é preciso ter uma conta Google. A criação não tem custo.

1. Abra no navegador a página de chaves do Google AI Studio: [aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey). Entre com a sua conta Google, se for pedido.
2. No primeiro acesso, o Google AI Studio pede que você aceite os Termos de Serviço. Para quem nunca usou o serviço, ele cria automaticamente um projeto e uma chave, que já aparecem na lista da página.
3. Se nenhuma chave aparecer, ative o botão "Criar chave de API", que pode estar em inglês como "Create API key", e siga a caixa de diálogo, escolhendo criar a chave num projeto novo ou num projeto existente.
4. Na lista de chaves, localize a sua chave, que é uma sequência longa de letras e números, e copie-a para a área de transferência.

Se a página disser que você não tem permissão para criar uma chave, o que costuma acontecer com contas de escola ou de empresa, use uma conta Google pessoal.

Trate a chave como uma senha: não a publique nem a envie a ninguém. Se suspeitar que ela vazou, crie uma chave nova, coloque a nova no complemento e no Sonarpad, e depois exclua a antiga.

## Configuração

Abra o menu do NVDA, entre em Preferências, Configurações, e escolha a categoria Descrição com Gemini. Cole a sua chave no primeiro campo e pressione o botão OK. Os campos são:

- Chave da API do Gemini: a chave criada no Google AI Studio.
- Modelo: o padrão é `gemini-3.1-flash-lite`, um modelo rápido e econômico. Se a Google desativar esse modelo, o complemento avisará que o modelo não foi encontrado. Nesse caso, basta escrever aqui o nome de um modelo atual.
- Prompt enviado com a imagem: as instruções enviadas com cada imagem. Podem ser editadas à vontade.
- Botão Restaurar o prompt padrão: volta ao prompt original.
- Tempo limite de espera, em segundos: o padrão é 60, e o valor pode ir de 10 a 300.

## Uso

Posicione o objeto de navegação sobre a imagem ou o controle e pressione NVDA+Shift+G. Na janela da descrição, os títulos, os parágrafos e as listas podem ser percorridos com os comandos do modo de navegação, e Escape fecha a janela. O comando pode ser trocado em Preferências, Definir comandos, categoria Descrição com Gemini.

O manual completo, com a lista de mensagens de erro, fica no próprio complemento: no NVDA, abra Ferramentas, Loja de complementos, aba Complementos instalados, selecione Descrição com Gemini e escolha Ajuda.

## Privacidade

A imagem vai direto do seu computador para a API da Google, sem intermediários. No nível gratuito da API, a Google pode usar o conteúdo enviado para melhorar os seus produtos, por isso evite descrever telas com dados sigilosos. A chave fica gravada em texto simples no arquivo de configuração do NVDA, no seu computador, e só é enviada à Google. O complemento fica desativado nas telas seguras do Windows.

## Licença

Copyright © 2026 Lucas Antonio Ferreira de Oliveira.

Este complemento é software livre, distribuído sob a Licença Pública Geral GNU, versão 3 (GPL v3). Você pode usá-lo, estudá-lo, modificá-lo e redistribuí-lo nos termos dessa licença. O texto completo está no arquivo `LICENSE`.

## Estrutura do repositório

- `addon`: o conteúdo do complemento, com o manifesto, o código em `globalPlugins/geminiDescriber` e o manual em `doc`.

Para gerar o pacote, compacte em formato zip o conteúdo da pasta `addon`, de modo que o arquivo `manifest.ini` fique na raiz do zip, e troque a extensão do arquivo para `.nvda-addon`.
