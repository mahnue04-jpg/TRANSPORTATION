"use strict";
(function () {
  var $ = function (id) { return document.getElementById(id); };
  var phrases = {
    en: {workspace:'Workspace', communications:'Communications', eyebrow:'YOUR PEOPLE. ONE WORKSPACE.', headline:'Meet here. Work together.', description:'A conversation, a shared screen, a next step. Bring your team into AMICOR Synapse without leaving your work behind.', ready:'Get ready to meet', preview:'Your camera preview stays on this device.', testcamera:'Preview camera', privacy:'Camera and microphone start off when you join. Turn them on when you are ready. Meetings and chat are not recorded by AMICOR.', meetingtitle:'Meeting title', create:'Create meeting', signin:'Sign in to AMICOR AI to host a meeting', yourname:'Your display name', join:'Join meeting', invitation:'This invitation gives access to the meeting. Share it only with intended participants.', room:'Your meeting space', live:'Connected', emptytitle:'A place to connect.', empty:'Start a meeting or open an invitation to bring everyone together.', mic:'Microphone off', micon:'Microphone on', camera:'Camera off', cameraon:'Camera on', share:'Share screen', sharing:'Stop sharing', audio:'Enable sound', leave:'Leave', link:'Meeting invitation', copy:'Copy link', expiry:'Invitation expires in 8 hours. Keep this link private.', lock:'Lock new invitations', unlock:'Unlock new invitations', end:'End for everyone', chat:'Meeting chat', message:'Message', send:'Send', chatprivacy:'Chat stays in this call. Copy notes into your Workspace if you want to keep them.', footer:'Connect your people. Continue your work.', return:'Return to Workspace →', unavailable:'Video service is not connected yet. Calls are unavailable.', available:'Video service configured · Ready to connect', copied:'Invitation copied.', left:'You left the meeting.', ended:'Meeting ended for everyone.', busy:'Connecting…', cameraerror:'Camera preview could not start. Check browser permission.', failed:'The request could not be completed. Please retry.', sound:'Click Enable sound to allow meeting audio.', joined:'You are connected. Camera and microphone are off.', locknote:'New invitation requests are locked. Previously issued access may remain valid for up to 5 minutes.', unlocked:'New invitations are open.', reconnecting:'Reconnecting…', disconnected:'Disconnected. Join again to reconnect.'},
    so: {workspace:'Goobta shaqada',communications:'Isgaarsiinta',eyebrow:'DADKAAGA. HAL GOOB SHAQO.',headline:'Halkan ku kulma. Wada shaqeeya.',description:'Wada hadal, shaashad wadaag iyo tallaabada xigta. Kooxdaada ku soo dhawoow AMICOR Synapse.',ready:'U diyaargarow kulanka',preview:'Muuqaalka kamaraddu wuxuu ku ekaanayaa qalabkan.',testcamera:'Tijaabi kamaradda',privacy:'Kamaradda iyo makarafoonku way dansan yihiin markaad ku biirto. AMICOR ma duubo kulamada iyo farriimaha.',meetingtitle:'Cinwaanka kulanka',create:'Abuur kulan',signin:'Gal Nova si aad kulan u martigeliso',yourname:'Magacaaga',join:'Ku biir kulanka',invitation:'Martiqaadkani wuxuu oggolaanayaa gelitaanka kulanka. La wadaag dadka loogu talagalay oo keliya.',room:'Goobta kulankaaga',live:'Ku xiran',emptytitle:'Goob lagu wada xiriiro.',empty:'Bilow kulan ama fur martiqaad.',mic:'Makarafoonka waa dansan yahay',micon:'Makarafoonka waa shidan yahay',camera:'Kamaradda waa dansan tahay',cameraon:'Kamaradda waa shidan tahay',share:'Wadaag shaashadda',sharing:'Jooji wadaagista',audio:'Daar codka',leave:'Ka bax',link:'Martiqaadka kulanka',copy:'Koobi xiriiriyaha',expiry:'Martiqaadku wuxuu dhacayaa 8 saacadood gudahood. Xiriiriyahan sir ku hay.',lock:'Xir martiqaadyada cusub',unlock:'Fur martiqaadyada cusub',end:'U soo afjar dhammaan',chat:'Farriimaha kulanka',message:'Farriin',send:'Dir',chatprivacy:'Farriimuhu waxay ku ekaanayaan kulankan. Qoraallada ku koobi goobta shaqada si aad u kaydiso.',footer:'Isku xir dadkaaga. Sii wad shaqadaada.',return:'Ku noqo goobta shaqada →',unavailable:'Adeegga muuqaalka weli lama xirin. Wicitaanno lama heli karo.',available:'Adeegga muuqaalka waa la diyaariyey',copied:'Martiqaadka waa la koobiyey.',left:'Waad ka baxday kulanka.',ended:'Kulankii waa la soo afjaray.',busy:'Waa la isku xirayaa…',cameraerror:'Kamaradda lama bilaabi karin. Hubi oggolaanshaha biraawsarka.',failed:'Codsiga lama dhammaystirin. Mar kale isku day.',sound:'Guji Daar codka si aad u maqasho kulanka.',joined:'Waad ku xiran tahay. Kamaradda iyo makarafoonku way dansan yihiin.',locknote:'Martiqaadyada cusub waa xiran yihiin. Gelitaan hore ayaa shaqayn kara ilaa 5 daqiiqo.',unlocked:'Martiqaadyada cusub waa furan yihiin.',reconnecting:'Dib ayaa la isugu xirayaa…',disconnected:'Xiriirkii wuu go’ay. Mar kale ku biir.'},
    ar: {workspace:'مساحة العمل',communications:'الاتصالات',eyebrow:'فريقك. مساحة عمل واحدة.',headline:'اجتمعوا هنا. اعملوا معًا.',description:'محادثة وشاشة مشتركة وخطوة تالية. اجمع فريقك في AMICOR Synapse.',ready:'استعد للاجتماع',preview:'معاينة الكاميرا تبقى على هذا الجهاز.',testcamera:'معاينة الكاميرا',privacy:'الكاميرا والميكروفون مغلقان عند الانضمام. لا تسجل AMICOR الاجتماعات أو الدردشة.',meetingtitle:'عنوان الاجتماع',create:'إنشاء اجتماع',signin:'سجل الدخول إلى Nova لاستضافة اجتماع',yourname:'اسم العرض',join:'انضم إلى الاجتماع',invitation:'تتيح الدعوة دخول الاجتماع. شاركها فقط مع المشاركين المقصودين.',room:'مساحة اجتماعك',live:'متصل',emptytitle:'مكان للتواصل.',empty:'ابدأ اجتماعًا أو افتح دعوة.',mic:'الميكروفون مغلق',micon:'الميكروفون مفتوح',camera:'الكاميرا مغلقة',cameraon:'الكاميرا مفتوحة',share:'مشاركة الشاشة',sharing:'إيقاف المشاركة',audio:'تفعيل الصوت',leave:'مغادرة',link:'دعوة الاجتماع',copy:'نسخ الرابط',expiry:'تنتهي الدعوة خلال 8 ساعات. احتفظ بالرابط خاصًا.',lock:'قفل الدعوات الجديدة',unlock:'فتح الدعوات الجديدة',end:'إنهاء للجميع',chat:'دردشة الاجتماع',message:'رسالة',send:'إرسال',chatprivacy:'تبقى الدردشة في هذه المكالمة. انسخ الملاحظات إلى مساحة العمل لحفظها.',footer:'اجمع فريقك. واصل عملك.',return:'العودة إلى مساحة العمل ←',unavailable:'خدمة الفيديو غير متصلة بعد. المكالمات غير متاحة.',available:'تم إعداد خدمة الفيديو',copied:'تم نسخ الدعوة.',left:'لقد غادرت الاجتماع.',ended:'انتهى الاجتماع للجميع.',busy:'جارٍ الاتصال…',cameraerror:'تعذر تشغيل الكاميرا. تحقق من إذن المتصفح.',failed:'تعذر إكمال الطلب. حاول مرة أخرى.',sound:'اضغط تفعيل الصوت لسماع الاجتماع.',joined:'أنت متصل. الكاميرا والميكروفون مغلقان.',locknote:'الدعوات الجديدة مقفلة. قد يظل الوصول السابق صالحًا لمدة 5 دقائق.',unlocked:'الدعوات الجديدة مفتوحة.',reconnecting:'جارٍ إعادة الاتصال…',disconnected:'انقطع الاتصال. انضم مجددًا.'},
    fr: {workspace:'Espace de travail',communications:'Communications',eyebrow:'VOTRE ÉQUIPE. UN SEUL ESPACE.',headline:'Rencontrez-vous ici. Travaillez ensemble.',description:'Une conversation, un écran partagé, une prochaine étape. Retrouvez votre équipe dans AMICOR Synapse.',ready:'Préparez votre réunion',preview:'L’aperçu de la caméra reste sur cet appareil.',testcamera:'Aperçu de la caméra',privacy:'Caméra et microphone désactivés à l’arrivée. AMICOR n’enregistre ni les réunions ni le chat.',meetingtitle:'Titre de la réunion',create:'Créer une réunion',signin:'Connectez-vous à Nova pour organiser une réunion',yourname:'Votre nom affiché',join:'Rejoindre',invitation:'Cette invitation donne accès à la réunion. Partagez-la uniquement avec les participants prévus.',room:'Votre espace de réunion',live:'Connecté',emptytitle:'Un lieu pour échanger.',empty:'Créez une réunion ou ouvrez une invitation.',mic:'Microphone désactivé',micon:'Microphone activé',camera:'Caméra désactivée',cameraon:'Caméra activée',share:'Partager l’écran',sharing:'Arrêter le partage',audio:'Activer le son',leave:'Quitter',link:'Invitation à la réunion',copy:'Copier le lien',expiry:'L’invitation expire dans 8 heures. Gardez ce lien privé.',lock:'Verrouiller les nouvelles invitations',unlock:'Déverrouiller les invitations',end:'Terminer pour tous',chat:'Chat de la réunion',message:'Message',send:'Envoyer',chatprivacy:'Le chat reste dans cet appel. Copiez vos notes dans votre espace de travail pour les conserver.',footer:'Connectez votre équipe. Poursuivez votre travail.',return:'Retour à l’espace de travail →',unavailable:'Service vidéo non connecté. Appels indisponibles.',available:'Service vidéo configuré',copied:'Invitation copiée.',left:'Vous avez quitté la réunion.',ended:'Réunion terminée pour tous.',busy:'Connexion…',cameraerror:'Impossible de lancer la caméra. Vérifiez l’autorisation du navigateur.',failed:'Impossible de terminer la demande. Réessayez.',sound:'Cliquez sur Activer le son pour écouter.',joined:'Vous êtes connecté. Caméra et microphone désactivés.',locknote:'Nouvelles invitations verrouillées. Les accès déjà délivrés peuvent rester valables pendant 5 minutes.',unlocked:'Nouvelles invitations ouvertes.',reconnecting:'Reconnexion…',disconnected:'Déconnecté. Rejoignez à nouveau.'},
    es: {workspace:'Espacio de trabajo',communications:'Comunicaciones',eyebrow:'TU EQUIPO. UN SOLO ESPACIO.',headline:'Reúnanse aquí. Trabajen juntos.',description:'Una conversación, una pantalla compartida, un siguiente paso. Reúne a tu equipo en AMICOR Synapse.',ready:'Prepara tu reunión',preview:'La vista previa de la cámara permanece en este dispositivo.',testcamera:'Vista previa de cámara',privacy:'Cámara y micrófono apagados al entrar. AMICOR no graba reuniones ni chat.',meetingtitle:'Título de reunión',create:'Crear reunión',signin:'Inicia sesión en Nova para organizar una reunión',yourname:'Tu nombre visible',join:'Unirse',invitation:'Esta invitación permite entrar. Compártela solo con los participantes previstos.',room:'Tu espacio de reunión',live:'Conectado',emptytitle:'Un lugar para conectar.',empty:'Crea una reunión o abre una invitación.',mic:'Micrófono apagado',micon:'Micrófono encendido',camera:'Cámara apagada',cameraon:'Cámara encendida',share:'Compartir pantalla',sharing:'Dejar de compartir',audio:'Activar sonido',leave:'Salir',link:'Invitación de reunión',copy:'Copiar enlace',expiry:'La invitación caduca en 8 horas. Mantén este enlace privado.',lock:'Bloquear nuevas invitaciones',unlock:'Desbloquear invitaciones',end:'Terminar para todos',chat:'Chat de reunión',message:'Mensaje',send:'Enviar',chatprivacy:'El chat permanece en esta llamada. Copia las notas al espacio de trabajo para guardarlas.',footer:'Conecta a tu equipo. Continúa tu trabajo.',return:'Volver al espacio de trabajo →',unavailable:'El servicio de vídeo aún no está conectado. Llamadas no disponibles.',available:'Servicio de vídeo configurado',copied:'Invitación copiada.',left:'Saliste de la reunión.',ended:'Reunión terminada para todos.',busy:'Conectando…',cameraerror:'No se pudo iniciar la cámara. Revisa el permiso del navegador.',failed:'No se pudo completar la solicitud. Inténtalo de nuevo.',sound:'Pulsa Activar sonido para escuchar.',joined:'Conectado. Cámara y micrófono apagados.',locknote:'Nuevas invitaciones bloqueadas. El acceso anterior puede seguir vigente hasta 5 minutos.',unlocked:'Nuevas invitaciones abiertas.',reconnecting:'Reconectando…',disconnected:'Desconectado. Vuelve a unirte.'}
  };
  phrases.en.people = 'Participants'; phrases.en.newinvite = 'New invitation link'; phrases.en.expires = 'Invitation expires';
  phrases.so.people = 'Ka qaybgalayaasha'; phrases.so.newinvite = 'Xiriiriye martiqaad cusub'; phrases.so.expires = 'Martiqaadku wuxuu dhacayaa';
  phrases.ar.people = 'المشاركون'; phrases.ar.newinvite = 'رابط دعوة جديد'; phrases.ar.expires = 'تنتهي الدعوة';
  phrases.fr.people = 'Participants'; phrases.fr.newinvite = 'Nouveau lien d’invitation'; phrases.fr.expires = 'Expiration de l’invitation';
  phrases.es.people = 'Participantes'; phrases.es.newinvite = 'Nuevo enlace de invitación'; phrases.es.expires = 'La invitación caduca';
  phrases.en.rename = 'Save meeting name'; phrases.so.rename = 'Kaydi magaca kulanka'; phrases.ar.rename = 'حفظ اسم الاجتماع'; phrases.fr.rename = 'Enregistrer le nom'; phrases.es.rename = 'Guardar nombre';
  phrases.en.renamed = 'Meeting name saved.'; phrases.so.renamed = 'Magaca kulanka waa la kaydiyey.'; phrases.ar.renamed = 'تم حفظ اسم الاجتماع.'; phrases.fr.renamed = 'Nom de réunion enregistré.'; phrases.es.renamed = 'Nombre de reunión guardado.';
  phrases.en.joined = 'You are connected.'; phrases.so.joined = 'Waad ku xiran tahay.'; phrases.ar.joined = 'أنت متصل.'; phrases.fr.joined = 'Vous êtes connecté.'; phrases.es.joined = 'Estás conectado.';
  var invitedMeeting = null;
  var lang = 'en', configured = false, room = null, meeting = null, previewStream = null, connecting = false;
  try { lang = localStorage.getItem('amicor_nova_screen_language') || localStorage.getItem('amicor_synapse_language') || 'en'; } catch (_) {}
  if (!phrases[lang]) lang = 'en';
  var t = function (key) { return phrases[lang][key] || phrases.en[key] || key; };
  function translate() {
    document.documentElement.lang = lang; document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr';
    document.querySelectorAll('[data-i]').forEach(function (el) { el.textContent = t(el.getAttribute('data-i')); });
    $('language').value = lang;
    $('connection').textContent = t(configured ? 'available' : 'unavailable');
    if (room) { controlLabels(); participants(); }
    if (meeting) invitationExpiry();
  }
  $('language').addEventListener('change', function () {
    var requested = $('language').value;
    var planned = window.AmiCorLanguage && window.AmiCorLanguage.rollout && window.AmiCorLanguage.rollout.indexOf(requested) >= 0;
    if (planned) {
      try { localStorage.setItem('amicor_nova_screen_language', requested); } catch (_) {}
      if (window.AmiCorLanguage.push) window.AmiCorLanguage.push(requested);
      lang = 'en';
      translate();
      if (window.AmiCorLanguage.applyNotice) window.AmiCorLanguage.applyNotice($('language-rollout-notice'), requested);
      return;
    }
    lang = phrases[requested] ? requested : 'en';
    try { localStorage.setItem('amicor_synapse_language', lang); localStorage.setItem('amicor_nova_screen_language', lang); } catch (_) {}
    if (window.AmiCorLanguage && window.AmiCorLanguage.push) window.AmiCorLanguage.push(lang);
    if (window.AmiCorLanguage && window.AmiCorLanguage.applyNotice) window.AmiCorLanguage.applyNotice($('language-rollout-notice'), '');
    translate();
  });
  function notice(text) { $('notice').textContent = text; $('notice').hidden = !text; }
  function token() { return window.AmiCorSession && window.AmiCorSession.getAccessToken(); }
  async function api(path, method, data, guest) {
    var headers = {'Content-Type':'application/json'};
    if (!guest && token()) headers.Authorization = 'Bearer ' + token();
    var response = await fetch('/api/nova/synapse' + path, {method:method || 'GET',headers:headers,body:data ? JSON.stringify(data) : undefined,cache:'no-store'});
    var result = await response.json();
    if (!response.ok) throw new Error(response.status === 503 && !configured ? t('unavailable') : (result.detail || t('failed')));
    return result;
  }
  var invite = new URLSearchParams(location.hash.slice(1));
  var guest = !!(invite.get('room') && invite.get('invite'));
  $('guest-form').hidden = !guest; $('host-setup').hidden = guest;
  translate();
  function stopPreview() { if (previewStream) previewStream.getTracks().forEach(function (track) { track.stop(); }); previewStream = null; $('preview').srcObject = null; $('preview').style.display = 'none'; $('preview-placeholder').hidden = false; }
  $('preview-button').addEventListener('click', async function () {
    try { if (previewStream) { stopPreview(); return; } previewStream = await navigator.mediaDevices.getUserMedia({video:true,audio:false}); $('preview').srcObject = previewStream; $('preview').style.display = 'block'; $('preview-placeholder').hidden = true; } catch (_) { notice(t('cameraerror')); }
  });
  function controls(active) { ['call-controls','chat-panel','live-badge','participants'].forEach(function (id) { $(id).hidden = !active; }); $('host-controls').hidden = !(active && meeting && meeting.host); $('rename-form').hidden = !(active && meeting && meeting.host); $('share').hidden = !(navigator.mediaDevices && typeof navigator.mediaDevices.getDisplayMedia === 'function'); }
  function controlLabels() { [['mic',room.localParticipant.isMicrophoneEnabled ? 'micon':'mic'],['camera',room.localParticipant.isCameraEnabled ? 'cameraon':'camera'],['share',room.localParticipant.isScreenShareEnabled ? 'sharing':'share'],['lock',meeting.locked ? 'unlock':'lock']].forEach(function (pair) { $(pair[0]).setAttribute('data-i',pair[1]); $(pair[0]).textContent = t(pair[1]); }); if (room.state === 'connected') $('room-status').textContent = t('joined') + ' ' + t(room.localParticipant.isMicrophoneEnabled ? 'micon' : 'mic') + ' · ' + t(room.localParticipant.isCameraEnabled ? 'cameraon' : 'camera'); }
  function participants() {
    if (!room) return;
    var names = [room.localParticipant.name || 'Host'];
    room.remoteParticipants.forEach(function (person) { names.push(person.name || 'Participant'); });
    $('participants').textContent = t('people') + ' (' + names.length + '): ' + names.join(', ');
  }
  function invitationExpiry() {
    if (meeting && meeting.expires_at) $('invite-expiry').textContent = t('expires') + ': ' + new Date(meeting.expires_at).toLocaleString(lang) + '. ' + t('invitation');
  }
  function showInvitation(created) {
    invitedMeeting = created.meeting_id;
    $('invite-link').value = location.origin + created.invite_path;
    $('invitation-controls').hidden = false;
    $('invite-expiry').textContent = t('expires') + ': ' + new Date(created.expires_at).toLocaleString(lang) + '. ' + t('invitation');
  }
  function addChat(name, text) { var li = document.createElement('li'); li.textContent = name + ': ' + text; $('chat-log').appendChild(li); while ($('chat-log').children.length > 100) $('chat-log').firstChild.remove(); li.scrollIntoView({block:'nearest'}); }
  function tile(track, participant) {
    var el = track.attach(); el.autoplay = true;
    if (track.kind === 'audio') { el.dataset.synapseTrack = track.sid || ''; $('stage').appendChild(el); return; }
    var wrapper = document.createElement('div'); wrapper.className = 'tile'; wrapper.dataset.synapseTrack = track.sid || ''; var name = document.createElement('p'); name.textContent = participant.name || 'Participant';
    if (participant === room.localParticipant) el.muted = true;
    wrapper.appendChild(el); wrapper.appendChild(name); $('stage').appendChild(wrapper);
  }
  function removeTrack(track) { track.detach().forEach(function (el) { var wrapper = el.closest('.tile'); (wrapper || el).remove(); }); }
  async function connect(result) {
    if (connecting) return;
    connecting = true; notice(t('busy')); stopPreview();
    if (room) await room.disconnect();
    var current = new LivekitClient.Room({adaptiveStream:true,dynacast:true,audioCaptureDefaults:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
    room = current; meeting = result;
    if (invitedMeeting !== result.meeting_id) { $('invitation-controls').hidden = true; $('invite-link').value = ''; }
    $('stage').replaceChildren(); $('chat-log').replaceChildren();
    current.on(LivekitClient.RoomEvent.TrackSubscribed, function (track, publication, participant) { tile(track, participant); });
    current.on(LivekitClient.RoomEvent.TrackUnsubscribed, removeTrack);
    current.on(LivekitClient.RoomEvent.ParticipantConnected, participants);
    current.on(LivekitClient.RoomEvent.ParticipantDisconnected, participants);
    current.on(LivekitClient.RoomEvent.LocalTrackPublished, function (publication) { if (publication.track) tile(publication.track,current.localParticipant); controlLabels(); });
    current.on(LivekitClient.RoomEvent.LocalTrackUnpublished, function (publication) { if (publication.track) removeTrack(publication.track); controlLabels(); });
    current.on(LivekitClient.RoomEvent.DataReceived, function (data, participant) { if (!participant || data.byteLength > 12000) return; try { var msg = JSON.parse(new TextDecoder().decode(data)); if (typeof msg.text === 'string') addChat(participant.name || 'Participant',msg.text.slice(0,2000)); } catch (_) {} });
    current.on(LivekitClient.RoomEvent.AudioPlaybackStatusChanged, function () { if (!current.canPlaybackAudio) notice(t('sound')); });
    current.on(LivekitClient.RoomEvent.Reconnecting, function () { $('room-status').textContent = t('reconnecting'); });
    current.on(LivekitClient.RoomEvent.Reconnected, controlLabels);
    current.on(LivekitClient.RoomEvent.TrackMuted, controlLabels);
    current.on(LivekitClient.RoomEvent.TrackUnmuted, controlLabels);
    current.on(LivekitClient.RoomEvent.Disconnected, function () { if (room !== current) return; controls(false); $('stage').replaceChildren(); $('room-status').textContent = t('disconnected'); });
    try { await current.connect(result.server_url,result.participant_token); $('meeting-title').textContent = result.title; $('meeting-title').removeAttribute('data-i'); $('rename-title').value = result.title; controls(true); controlLabels(); participants(); invitationExpiry(); notice(''); }
    catch (_) { await current.disconnect(); room = null; controls(false); notice(t('failed')); }
    finally { connecting = false; }
  }
  async function refreshMeetings() {
    if (!token() || guest) return;
    var meetings = await api('/meetings'); $('meetings').replaceChildren();
    meetings.forEach(function (row) { var button = document.createElement('button'); button.className = 'secondary'; button.textContent = row.title; button.addEventListener('click', function () { host(row.meeting_id).catch(function (err) { notice(err.message); }); }); $('meetings').appendChild(button); });
  }
  async function host(id) { var result = await api('/meetings/' + encodeURIComponent(id) + '/host','POST'); await connect(result); }
  $('create-form').addEventListener('submit', async function (event) {
    event.preventDefault(); $('create').disabled = true;
    try { var created = await api('/meetings','POST',{title:$('title').value.trim()}); showInvitation(created); await refreshMeetings(); await host(created.meeting_id); } catch (err) { notice(err.message); } finally { $('create').disabled = !configured || !token(); }
  });
  $('guest-form').addEventListener('submit', async function (event) { event.preventDefault(); $('guest-join').disabled = true; try { await connect(await api('/meetings/'+encodeURIComponent(invite.get('room'))+'/join','POST',{invite:invite.get('invite'),name:$('name').value.trim()},true)); } catch (err) { notice(err.message); } finally { $('guest-join').disabled = !configured; } });
  $('renew-invite').addEventListener('click', async function () { if (!meeting || !meeting.host) return; $('renew-invite').disabled = true; try { showInvitation(await api('/meetings/'+meeting.meeting_id+'/invitation','POST')); } catch (err) { notice(err.message); } finally { $('renew-invite').disabled = false; } });
  $('rename-form').addEventListener('submit', async function (event) {
    event.preventDefault(); if (!meeting || !meeting.host) return;
    $('rename').disabled = true;
    try { var updated = await api('/meetings/' + meeting.meeting_id + '/title','PATCH',{title:$('rename-title').value.trim()}); meeting.title = updated.title; $('meeting-title').textContent = updated.title; await refreshMeetings(); notice(t('renamed')); } catch (err) { notice(err.message); } finally { $('rename').disabled = false; }
  });
  $('copy').addEventListener('click', async function () { try { await navigator.clipboard.writeText($('invite-link').value); notice(t('copied')); } catch (_) { $('invite-link').select(); } });
  [['mic','setMicrophoneEnabled','isMicrophoneEnabled'],['camera','setCameraEnabled','isCameraEnabled'],['share','setScreenShareEnabled','isScreenShareEnabled']].forEach(function (item) { $(item[0]).addEventListener('click', async function () { if (!room) return; $(item[0]).disabled = true; try { await room.localParticipant[item[1]](!room.localParticipant[item[2]]); controlLabels(); } catch (_) { notice(t('failed')); } finally { $(item[0]).disabled = false; } }); });
  $('audio').addEventListener('click', async function () { if (room) { try { await room.startAudio(); notice(''); } catch (_) { notice(t('sound')); } } });
  $('leave').addEventListener('click', async function () { if (room) await room.disconnect(); room = null; controls(false); $('stage').replaceChildren(); notice(t('left')); });
  $('lock').addEventListener('click', async function () { if (!meeting || !meeting.host) return; try { var update = await api('/meetings/'+meeting.meeting_id+'/lock','PATCH',{locked:!meeting.locked}); meeting.locked = update.locked; controlLabels(); notice(t(meeting.locked ? 'locknote':'unlocked')); } catch (err) { notice(err.message); } });
  $('end').addEventListener('click', async function () { if (!meeting || !meeting.host) return; $('end').disabled = true; try { await api('/meetings/'+meeting.meeting_id+'/end','POST'); if (room) await room.disconnect(); room = null; controls(false); $('invitation-controls').hidden = true; notice(t('ended')); await refreshMeetings(); } catch (err) { notice(err.message); } finally { $('end').disabled = false; } });
  $('chat-form').addEventListener('submit', async function (event) { event.preventDefault(); if (!room) return; var text = $('chat-input').value.trim(); if (!text) return; try { await room.localParticipant.publishData(new TextEncoder().encode(JSON.stringify({text:text})),{reliable:true}); addChat(room.localParticipant.name || 'You',text); $('chat-input').value = ''; } catch (_) { notice(t('failed')); } });
  window.addEventListener('pagehide', function () { stopPreview(); if (room) room.disconnect(); });
  (async function () { if (window.AmiCorSession && window.AmiCorSession.restore) await window.AmiCorSession.restore(); if (window.AmiCorLanguage && window.AmiCorLanguage.pull) { try { var accountLang = await window.AmiCorLanguage.pull(); if (accountLang && phrases[accountLang]) lang = accountLang; } catch (_) {} } var result = await api('/status',null,null,true); configured = result.configured; translate(); $('create').disabled = !configured || !token(); $('guest-join').disabled = !configured; $('signin').hidden = !!token(); await refreshMeetings(); })().catch(function (err) { configured = false; $('create').disabled = true; $('guest-join').disabled = true; notice(err.message); });
}());
