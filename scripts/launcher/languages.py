"""Installer and launcher texts, available before any language package exists.

Only the native launcher and the Runner read this file. Every other interface
text is English source text translated by installed language packages.
"""

# Languages offered before the VTT opens; the official Translator supplies the rest of the VTT.
LANGUAGES = ('en', 'pt-BR', 'es')

LAUNCHER = {
    'en': [
        'Your tabletop, ready to play.',
        'Start VTT',
        'Prepare and start',
        'Stop VTT',
        'Open VTT',
        'Verify installation',
        'Repair installation',
        'Open logs',
        'Settings',
        'Language',
        'Port',
        'Open browser when ready',
        'Save',
        'Back',
        'Ready to start',
        'Preparing installation…',
        'Starting VTT…',
        'Verifying installation…',
        'VTT is running',
        'Stopping VTT…',
        'Could not complete the task. See details below.',
        'Installation verified',
        'Close the launcher and stop the VTT?',
        'Stop and close',
        'Keep open',
        'Wait for preparation to finish before closing.',
        'Port must be between 1 and 65535.',
        'Details',
        'Settings saved',
        'Another launcher is open for this installation.',
        'Close',
        'Updates',
        'Manage updates in the VTT’s Settings.',
        'Language of the launcher and of a new VTT.',
    ],
    'pt-BR': [
        'Sua mesa, pronta para jogar.',
        'Iniciar VTT',
        'Preparar e iniciar',
        'Parar VTT',
        'Abrir VTT',
        'Verificar instalação',
        'Reparar instalação',
        'Abrir logs',
        'Configurações',
        'Idioma',
        'Porta',
        'Abrir navegador quando estiver pronto',
        'Salvar',
        'Voltar',
        'Pronto para iniciar',
        'Preparando instalação…',
        'Iniciando VTT…',
        'Verificando instalação…',
        'VTT em execução',
        'Encerrando VTT…',
        'Não foi possível concluir. Veja os detalhes abaixo.',
        'Instalação verificada',
        'Fechar o launcher e encerrar o VTT?',
        'Encerrar e fechar',
        'Manter aberto',
        'Aguarde o preparo terminar antes de fechar.',
        'A porta deve estar entre 1 e 65535.',
        'Detalhes',
        'Configurações salvas',
        'Outro launcher está aberto para esta instalação.',
        'Fechar',
        'Atualizações',
        'Gerencie as atualizações nas Configurações do VTT.',
        'Idioma do launcher e de um VTT novo.',
    ],
    'es': [
        'Tu mesa, lista para jugar.',
        'Iniciar VTT',
        'Preparar e iniciar',
        'Detener VTT',
        'Abrir VTT',
        'Verificar instalación',
        'Reparar instalación',
        'Abrir registros',
        'Configuración',
        'Idioma',
        'Puerto',
        'Abrir navegador cuando esté listo',
        'Guardar',
        'Volver',
        'Listo para iniciar',
        'Preparando instalación…',
        'Iniciando VTT…',
        'Verificando instalación…',
        'VTT en ejecución',
        'Deteniendo VTT…',
        'No se pudo completar. Consulta los detalles.',
        'Instalación verificada',
        '¿Cerrar el launcher y detener el VTT?',
        'Detener y cerrar',
        'Mantener abierto',
        'Espera a que termine la preparación para cerrar.',
        'El puerto debe estar entre 1 y 65535.',
        'Detalles',
        'Configuración guardada',
        'Ya hay otro launcher abierto para esta instalación.',
        'Cerrar',
        'Actualizaciones',
        'Gestiona las actualizaciones en la Configuración del VTT.',
        'Idioma del launcher y de un VTT nuevo.',
    ],
}

RUNNER = {
    'pt-BR': {
        'The default marketplace key file failed its integrity check.':
            'O arquivo de chaves do marketplace padrão não passou na verificação de integridade.',
        'Configure: {config}\nEnter = keep current value. Ctrl+C = cancel.':
            'Configurar: {config}\nEnter = manter o valor atual. Ctrl+C = cancelar.',
        'Configuration saved.':
            'Configuração salva.',
        'Default marketplace installed. Public keys: {path}':
            'Marketplace padrão instalado. Chaves públicas: {path}',
        'The data directory must be separate from the project root.':
            'A pasta de dados deve ser diferente da raiz do projeto.',
        'Set a private DJANGO_SECRET_KEY of at least 50 characters in {config}.':
            'Defina uma DJANGO_SECRET_KEY privada com pelo menos 50 caracteres em {config}.',
        'Preparing the database and application files...':
            'Preparando o banco de dados e os arquivos da aplicação...',
        'The server could not start. Check the Runner log for details.':
            'O servidor não conseguiu iniciar. Consulte o log do Runner para mais detalhes.',
        'The default marketplace redirected to an insecure address.':
            'O marketplace padrão redirecionou para um endereço inseguro.',
        'Could not download the default marketplace public keys.':
            'Não foi possível baixar as chaves públicas do marketplace padrão.',
        'The default marketplace public keys are invalid.':
            'As chaves públicas do marketplace padrão são inválidas.',
        'Could not read the Runner configuration at {path}.':
            'Não foi possível ler a configuração do Runner em {path}.',
        'Configuration cancelled; answers were not saved. Run interactively to configure, or use --check for unattended checks.':
            'Configuração cancelada; as respostas não foram salvas. Execute no modo interativo para configurar ou use --check para verificar sem interação.',
        'The official marketplace signing key conflicts with the configured trust store.':
            'A chave de assinatura oficial do Marketplace conflita com as chaves de confiança configuradas.',
        'Could not update the configuration at {config}: {error}':
            'Não foi possível atualizar a configuração em {config}: {error}',
        'Settings moved from .env into the VTT: {names}':
            'Configurações movidas do .env para o VTT: {names}',
        'GRAVEWRIGHT_PORT must be a number from 1 to 65535.':
            'GRAVEWRIGHT_PORT deve ser um número de 1 a 65535.',
        'Gravewright Runner: install data and run locally.':
            'Gravewright Runner: preparar os dados e executar localmente.',
        'Override the persistent user-data directory.':
            'Usar outra pasta para o estado persistente do Runner.',
        'Use this port for this run without editing configuration.':
            'Usar esta porta nesta execução sem alterar a configuração.',
        'Print the address without opening a browser.':
            'Exibir o endereço sem abrir o navegador.',
        'Prepare and check the installation, then exit.':
            'Preparar e verificar a instalação e encerrar.',
        'Could not check for updates. See {log}':
            'Não foi possível verificar se há atualizações. Consulte {log}',
        'Ask personal settings and configure the official marketplace automatically, then exit.':
            'Configurar a instalação e o marketplace oficial automaticamente e encerrar.',
        'The configured marketplace public keys could not be read or are invalid.':
            'Não foi possível ler as chaves públicas configuradas do Marketplace ou elas são inválidas.',
        'Gravewright Runner is already using this data directory. Close the other Runner before starting again.':
            'O Gravewright Runner já está usando esta pasta de dados. Feche o outro Runner antes de iniciar novamente.',
        'Port {port} is unavailable. Close the program using it or change GRAVEWRIGHT_PORT in the Runner configuration.':
            'A porta {port} está indisponível. Feche o programa que está usando essa porta ou altere GRAVEWRIGHT_PORT na configuração do Runner.',
        'Gravewright Runner - {version}\nConfig: {config}\nDatabase: {database}\nMedia: {media}\nRunner state: {directory}\nLog: {log}':
            'Gravewright Runner - {version}\nConfiguração: {config}\nBanco de dados: {database}\nMídia: {media}\nEstado do Runner: {directory}\nLog: {log}',
        '\nGravewright Runner stopped.':
            '\nGravewright Runner encerrado.',
        'Gravewright is ready: {url}':
            'Gravewright está pronto: {url}',
        'Gravewright Runner checks passed.':
            'Verificações do Gravewright Runner concluídas com sucesso.',
        'Gravewright Runner stopped.':
            'Gravewright Runner encerrado.',
        'Gravewright Runner could not start. See {log}':
            'O Gravewright Runner não conseguiu iniciar. Consulte {log}',
        'Gravewright Runner could not prepare its configuration. Check the data-directory permissions and installed dependencies.':
            'O Gravewright Runner não conseguiu preparar a configuração. Verifique as permissões da pasta de dados e as dependências instaladas.',
        'Invalid value.':
            'Valor inválido.',
        'Keep this window open. Press Ctrl+C to stop the Runner.':
            'Mantenha esta janela aberta. Pressione Ctrl+C para encerrar o Runner.',
        'Use 1-65535.':
            'Use um número de 1 a 65535.',
        'Enter a value.':
            'Informe um valor.',
        'Use at most 80 characters.':
            'Use no máximo 80 caracteres.',
        'Open the address above in your browser.':
            'Abra o endereço acima no navegador.',
        'Table name':
            'Nome da mesa',
        'Port (1-65535)':
            'Porta (1-65535)',
        'Language ({languages})':
            'Idioma ({languages})',
        'Use {languages}.':
            'Use {languages}.',
        'Installing Translator…':
            'Instalando o Translator…',
        'Translator {version} installed.':
            'Translator {version} instalado.',
        'No connection. Continuing in English.':
            'Sem conexão. Continuando em inglês.',
        'Translator was not installed. Continuing in English.':
            'O Translator não foi instalado. Continuando em inglês.',
        'No connection. The marketplace was not configured.':
            'Sem conexão. O marketplace não foi configurado.',
        'The installed Translator is damaged.':
            'O Translator instalado está danificado.',
    },
    'es': {
        'The default marketplace key file failed its integrity check.':
            'El archivo de claves del Marketplace predeterminado no superó la comprobación de integridad.',
        'Configure: {config}\nEnter = keep current value. Ctrl+C = cancel.':
            'Configuración: {config}\nIntro = mantener el valor actual. Ctrl+C = cancelar.',
        'Configuration saved.':
            'Configuración guardada.',
        'Default marketplace installed. Public keys: {path}':
            'Marketplace predeterminado instalado. Claves públicas: {path}',
        'The data directory must be separate from the project root.':
            'El directorio de datos debe estar separado de la raíz del proyecto.',
        'Set a private DJANGO_SECRET_KEY of at least 50 characters in {config}.':
            'Define una DJANGO_SECRET_KEY privada de al menos 50 caracteres en {config}.',
        'Preparing the database and application files...':
            'Preparando la base de datos y los archivos de la aplicación...',
        'The server could not start. Check the Runner log for details.':
            'El servidor no pudo iniciarse. Consulta el registro de Runner para obtener más información.',
        'The default marketplace redirected to an insecure address.':
            'El Marketplace predeterminado redirigió a una dirección no segura.',
        'Could not download the default marketplace public keys.':
            'No se pudieron descargar las claves públicas del Marketplace predeterminado.',
        'The default marketplace public keys are invalid.':
            'Las claves públicas del Marketplace predeterminado no son válidas.',
        'Could not read the Runner configuration at {path}.':
            'No se pudo leer la configuración de Runner en {path}.',
        'Configuration cancelled; answers were not saved. Run interactively to configure, or use --check for unattended checks.':
            'Configuración cancelada; no se guardaron las respuestas. Ejecuta de forma interactiva para configurar o usa --check para comprobaciones sin supervisión.',
        'The official marketplace signing key conflicts with the configured trust store.':
            'La clave de firma del Marketplace oficial entra en conflicto con el almacén de confianza configurado.',
        'Could not update the configuration at {config}: {error}':
            'No se pudo actualizar la configuración en {config}: {error}',
        'Settings moved from .env into the VTT: {names}':
            'Configuración trasladada de .env al VTT: {names}',
        'GRAVEWRIGHT_PORT must be a number from 1 to 65535.':
            'GRAVEWRIGHT_PORT debe ser un número entre 1 y 65535.',
        'Gravewright Runner: install data and run locally.':
            'Gravewright Runner: instalar los datos y ejecutar localmente.',
        'Override the persistent user-data directory.':
            'Usar otro directorio de datos persistentes del usuario.',
        'Use this port for this run without editing configuration.':
            'Usar este puerto durante esta ejecución sin modificar la configuración.',
        'Print the address without opening a browser.':
            'Mostrar la dirección sin abrir un navegador.',
        'Prepare and check the installation, then exit.':
            'Preparar y comprobar la instalación; después, salir.',
        'Could not check for updates. See {log}':
            'No se pudo comprobar si hay actualizaciones. Consulta {log}',
        'Ask personal settings and configure the official marketplace automatically, then exit.':
            'Solicitar la configuración personal y configurar el Marketplace oficial automáticamente; luego salir.',
        'The configured marketplace public keys could not be read or are invalid.':
            'No se pudieron leer las claves públicas configuradas del Marketplace o no son válidas.',
        'Gravewright Runner is already using this data directory. Close the other Runner before starting again.':
            'Gravewright Runner ya está usando este directorio de datos. Cierra la otra instancia de Runner antes de volver a iniciarlo.',
        'Port {port} is unavailable. Close the program using it or change GRAVEWRIGHT_PORT in the Runner configuration.':
            'El puerto {port} no está disponible. Cierra el programa que lo usa o cambia GRAVEWRIGHT_PORT en la configuración de Runner.',
        'Gravewright Runner - {version}\nConfig: {config}\nDatabase: {database}\nMedia: {media}\nRunner state: {directory}\nLog: {log}':
            'Gravewright Runner - {version}\nConfiguración: {config}\nBase de datos: {database}\nArchivos multimedia: {media}\nEstado de Runner: {directory}\nRegistro: {log}',
        '\nGravewright Runner stopped.':
            '\nGravewright Runner se ha detenido.',
        'Gravewright is ready: {url}':
            'Gravewright está listo: {url}',
        'Gravewright Runner checks passed.':
            'Las comprobaciones de Gravewright Runner se completaron correctamente.',
        'Gravewright Runner stopped.':
            'Gravewright Runner se ha detenido.',
        'Gravewright Runner could not start. See {log}':
            'Gravewright Runner no pudo iniciarse. Consulta {log}',
        'Gravewright Runner could not prepare its configuration. Check the data-directory permissions and installed dependencies.':
            'Gravewright Runner no pudo preparar su configuración. Comprueba los permisos del directorio de datos y las dependencias instaladas.',
        'Invalid value.':
            'Valor no válido.',
        'Keep this window open. Press Ctrl+C to stop the Runner.':
            'Mantén esta ventana abierta. Pulsa Ctrl+C para detener Runner.',
        'Use 1-65535.':
            'Usa un valor entre 1 y 65535.',
        'Enter a value.':
            'Introduce un valor.',
        'Use at most 80 characters.':
            'Usa como máximo 80 caracteres.',
        'Open the address above in your browser.':
            'Abre la dirección anterior en tu navegador.',
        'Table name':
            'Nombre de la mesa',
        'Port (1-65535)':
            'Puerto (1-65535)',
        'Language ({languages})':
            'Idioma ({languages})',
        'Use {languages}.':
            'Usa {languages}.',
        'Installing Translator…':
            'Instalando Translator…',
        'Translator {version} installed.':
            'Translator {version} instalado.',
        'No connection. Continuing in English.':
            'Sin conexión. Se continúa en inglés.',
        'Translator was not installed. Continuing in English.':
            'Translator no se instaló. Se continúa en inglés.',
        'No connection. The marketplace was not configured.':
            'Sin conexión. El Marketplace no se configuró.',
        'The installed Translator is damaged.':
            'El Translator instalado está dañado.',
    },
}

# What an update breaks or changes; the VTT writes the analysis and the launcher shows it.
UPDATE_NOTICE = {
    'en': {
        'stops': 'Stops working',
        'may': 'May stop',
        'changes': 'Changes',
        'stops_total': 'Stop: {count}',
        'may_total': 'May stop: {count}',
        'changes_total': 'Change: {count}',
        'unaffected': 'No installed module is affected.',
        'package': '{name} {version} stops working.',
        'api_removed': '{name} {version} uses {api}, removed in {release}.',
        'api_changed': '{name} {version} uses {api}, changed in {release}.',
        'apis_removed': '{name} {version} uses removed APIs: {api}.',
        'apis_changed': '{name} {version} uses changed APIs: {api}.',
        'text': '{name} {version}: 1 text stays in English.',
        'texts': '{name} {version}: {count} texts stay in English.',
        'tables': 'Active in: {tables}.',
        'no_tables': 'Not active in any table.',
        'compatible': 'Compatible version: {version}',
        'no_compatible': 'No compatible version',
        'newer': 'Newer version: {version}',
        'no_newer': 'No newer version',
        'no_marketplace': 'Marketplace unavailable',
        'unpublished': 'Version {version} did not publish the list of changes.',
        'offline': 'No connection to GitHub.',
        'failed': 'Could not check for updates.',
        'current': 'No newer version available.',
        'checking': 'Checking for updates…',
        'unavailable': 'The list of changes of version {version} could not be downloaded.',
        'invalid': 'The list of changes of version {version} is invalid.',
        'available': 'Version {version} available',
        'view': 'View changes',
        'area_modules': 'Modules',
        'area_campaign': 'Campaign',
        'area_game': 'Game',
        'area_settings': 'Settings',
    },
    'pt-BR': {
        'stops': 'Para de funcionar',
        'may': 'Pode parar',
        'changes': 'Muda',
        'stops_total': 'Param: {count}',
        'may_total': 'Podem parar: {count}',
        'changes_total': 'Mudam: {count}',
        'unaffected': 'Nenhum módulo instalado é afetado.',
        'package': '{name} {version} para de funcionar.',
        'api_removed': '{name} {version} usa {api}, removida na {release}.',
        'api_changed': '{name} {version} usa {api}, alterada na {release}.',
        'apis_removed': '{name} {version} usa APIs removidas: {api}.',
        'apis_changed': '{name} {version} usa APIs alteradas: {api}.',
        'text': '{name} {version}: 1 texto fica em inglês.',
        'texts': '{name} {version}: {count} textos ficam em inglês.',
        'tables': 'Ativo em: {tables}.',
        'no_tables': 'Não está ativo em nenhuma mesa.',
        'compatible': 'Versão compatível: {version}',
        'no_compatible': 'Nenhuma versão compatível',
        'newer': 'Versão mais nova: {version}',
        'no_newer': 'Nenhuma versão mais nova',
        'no_marketplace': 'Marketplace indisponível',
        'unpublished': 'A versão {version} não publicou a lista de mudanças.',
        'offline': 'Sem conexão com o GitHub.',
        'failed': 'Não foi possível verificar se há atualizações.',
        'current': 'Nenhuma versão mais nova disponível.',
        'checking': 'Verificando atualizações…',
        'unavailable': 'Não foi possível baixar a lista de mudanças da versão {version}.',
        'invalid': 'A lista de mudanças da versão {version} é inválida.',
        'available': 'Versão {version} disponível',
        'view': 'Ver mudanças',
        'area_modules': 'Módulos',
        'area_campaign': 'Campanha',
        'area_game': 'Jogo',
        'area_settings': 'Configurações',
    },
    'es': {
        'stops': 'Deja de funcionar',
        'may': 'Puede dejar de funcionar',
        'changes': 'Cambia',
        'stops_total': 'Dejan de funcionar: {count}',
        'may_total': 'Pueden dejar de funcionar: {count}',
        'changes_total': 'Cambian: {count}',
        'unaffected': 'Ningún módulo instalado se ve afectado.',
        'package': '{name} {version} deja de funcionar.',
        'api_removed': '{name} {version} usa {api}, eliminada en la {release}.',
        'api_changed': '{name} {version} usa {api}, modificada en la {release}.',
        'apis_removed': '{name} {version} usa API eliminadas: {api}.',
        'apis_changed': '{name} {version} usa API modificadas: {api}.',
        'text': '{name} {version}: 1 texto queda en inglés.',
        'texts': '{name} {version}: {count} textos quedan en inglés.',
        'tables': 'Activo en: {tables}.',
        'no_tables': 'No está activo en ninguna mesa.',
        'compatible': 'Versión compatible: {version}',
        'no_compatible': 'Ninguna versión compatible',
        'newer': 'Versión más reciente: {version}',
        'no_newer': 'Ninguna versión más reciente',
        'no_marketplace': 'Marketplace no disponible',
        'unpublished': 'La versión {version} no publicó la lista de cambios.',
        'offline': 'Sin conexión con GitHub.',
        'failed': 'No se pudo comprobar si hay actualizaciones.',
        'current': 'No hay ninguna versión más reciente.',
        'checking': 'Buscando actualizaciones…',
        'unavailable': 'No se pudo descargar la lista de cambios de la versión {version}.',
        'invalid': 'La lista de cambios de la versión {version} no es válida.',
        'available': 'Versión {version} disponible',
        'view': 'Ver cambios',
        'area_modules': 'Módulos',
        'area_campaign': 'Campaña',
        'area_game': 'Juego',
        'area_settings': 'Configuración',
    },
}
