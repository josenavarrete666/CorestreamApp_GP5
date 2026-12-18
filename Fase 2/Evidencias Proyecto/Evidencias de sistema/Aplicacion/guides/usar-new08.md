# Cómo entrar a CoreStream App con Google y verificación en dos pasos

Esta guía sirve para administradores, líderes de equipo y desarrolladores, incluido el plan Básico. El acceso parte con una invitación de tu empresa. Puedes entrar con tu correo y contraseña o vincular Google para usarlo en los siguientes ingresos. Si la empresa exige verificación en dos pasos (2FA), CoreStream te pedirá un código adicional con cualquiera de las dos opciones.

## 1. Activa tu cuenta desde la invitación

1. Abre el enlace de invitación que recibiste de tu empresa.
2. Escribe tu nombre completo, elige y confirma tu contraseña de CoreStream y acepta la invitación.
3. Cuando veas **Cuenta creada**, pulsa **Ir a iniciar sesión**.
4. Ingresa con el correo de la invitación y la contraseña que acabas de crear. Conserva esta contraseña para que puedas volver a entrar si Google no está disponible.

## 2. Configura la verificación en dos pasos la primera vez

Si CoreStream muestra el QR de configuración al entrar, sigue estos pasos. Si ya configuraste el segundo factor, abre tu autenticador e ingresa el código vigente.

1. Desde tu teléfono, abre Google Authenticator, toca **+** y elige **Escanear código QR**. Apunta la cámara al QR que muestra CoreStream. [Ayuda de Google Authenticator](https://support.google.com/accounts/answer/1066447?hl=es-419)
2. Si abriste CoreStream en el mismo teléfono, despliega **¿Estás en el mismo teléfono? Usa la clave** y pulsa **Copiar clave**. En tu autenticador, elige ingresar una clave de configuración, pega la clave y selecciona **Basada en el tiempo**. Usa un nombre que reconozcas, como **CoreStream — Mi empresa**.
3. Guarda el **código de recuperación** que aparece en CoreStream en un lugar seguro, por ejemplo en un gestor de contraseñas. Puedes usarlo una sola vez. Mantén privados el QR, la clave de configuración y el código de recuperación.
4. Ingresa los **6 dígitos** que muestra tu autenticador y pulsa **Verificar código**. Cuando veas la pantalla de inicio de CoreStream, la configuración está lista.

## 3. Vincula tu cuenta Google una sola vez

1. Entra a CoreStream y abre **Ajustes** con el icono de engranaje.
2. Entra a **Seguridad de la cuenta**.
3. Escribe tu contraseña de CoreStream y pulsa **Vincular mi cuenta Google**.
4. En la ventana de Google, elige el **mismo correo** con el que aceptaste la invitación.
5. Comprueba que aparezca **Cuenta Google vinculada**. Tu empresa, tu rol y tus permisos siguen asociados a la cuenta CoreStream que ya usabas.

## 4. Entra con Google en los próximos accesos

1. En la pantalla de inicio de sesión, pulsa **Continuar con Google** y selecciona el correo que vinculaste.
2. Si CoreStream solicita el segundo factor, abre el autenticador, escribe el código vigente y pulsa **Verificar código**.
3. Al volver al inicio, encontrarás los proyectos y opciones que corresponden a tu rol. Puedes seguir usando tu correo y contraseña de CoreStream en cualquier momento.

## Para quien administra la empresa

1. Entra con tu cuenta de administrador y abre **Ajustes → Seguridad de la cuenta**.
2. Activa **Exigir 2FA en la empresa** para pedir el segundo factor a todas las personas de esa empresa. Activa **Habilitar acceso con Google** si quieres ofrecer esa opción. Puedes activar cualquiera por separado.
3. Pulsa **Guardar y volver a ingresar**. Las sesiones de la empresa deberán iniciar de nuevo. Avisa a tu equipo para que tenga el autenticador a mano. Puedes compartir los pasos 1 a 4 de esta guía.
4. Si más adelante desactivas la exigencia general de 2FA, las cuentas que ya lo configuraron seguirán usando el segundo factor.

## Si tienes problemas para entrar

| Qué ves | Qué hacer |
| --- | --- |
| Falta **Vincular mi cuenta Google** o **Continuar con Google** | Entra con correo y contraseña. Pide a tu administrador que revise si el acceso con Google está habilitado y configurado en esa versión de la app. |
| Google rechaza la cuenta o indica que no está vinculada | Comprueba que elegiste el correo de tu invitación y completa el paso 3 desde una sesión iniciada. |
| El código de seis dígitos no funciona | Selecciona la entrada correcta en tu autenticador, activa fecha y hora automáticas en el teléfono y prueba el próximo código. Cada código aceptado se usa una sola vez. |
| La pantalla indica que venció la verificación | Pulsa **Volver al inicio de sesión** e ingresa nuevamente. La verificación dura cinco minutos. |
| Perdiste acceso al autenticador | Escribe el código de recuperación en el campo del segundo factor. Es de un solo uso. Si ya lo usaste o también lo perdiste, contacta al soporte de tu empresa. |
| Olvidaste la contraseña de CoreStream | Usa **¿Olvidaste tu contraseña?** en la pantalla de ingreso. Si tu cuenta tiene 2FA, seguirás necesitando el segundo factor. |

El recorrido con Google y 2FA se comprobó en **CoreStream App desde el navegador**. El equipo técnico puede preparar y validar el acceso nativo con la [guía de configuración de NEW-08](../docs/autenticacion-new08.md).
