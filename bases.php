<?php
// Ouvre Adminer pour Settinger. Refuse toute page qui ne vient pas du bouton « Explorer ».
$reglages = json_decode((string) @file_get_contents((string) getenv('SETTINGER_BASES')), true);
$hote = is_array($reglages) ? $reglages['hote'] : '';
if ($hote === '' || ($_SERVER['HTTP_HOST'] ?? '') !== $hote) {
    http_response_code(403);
    exit('Adresse refusée.');
}
// Ticket à usage unique : seul celui qui réussit à retirer le fichier peut entrer
$fichier = preg_replace('/\.json$/', '.ticket', (string) getenv('SETTINGER_BASES'));
$ticket = json_decode((string) @file_get_contents($fichier), true);
if (is_string($_GET['ticket'] ?? null) && is_string($ticket) && hash_equals($ticket, $_GET['ticket']) && @unlink($fichier)) {
    setcookie('settinger_bases', $reglages['cle'], ['path' => '/', 'httponly' => true, 'samesite' => 'Lax']);
    unset($_GET['ticket']);
    header('Referrer-Policy: no-referrer');
    header('Location: /?' . http_build_query($_GET), true, 303);
    exit;
}
if (!is_string($_COOKIE['settinger_bases'] ?? null) || !hash_equals($reglages['cle'], $_COOKIE['settinger_bases'])) {
    http_response_code(403);
    header('Content-Type: text/html; charset=utf-8');
    exit('Ouvre cette page avec le bouton « Explorer » de Settinger.');
}
// Adminer demande à son site s'il existe une nouvelle version : rien ne doit sortir de ce PC
header_register_callback(function () {
    foreach (headers_list() as $h) {
        if (stripos($h, 'Content-Security-Policy:') === 0) {
            header(str_replace('https://www.adminer.org', "'self'", $h));
        }
    }
});

function adminer_object()
{
    return new class extends \Adminer\Adminer {
        function loginForm()
        {
            echo '<p style="max-width:60ch">Entre un compte de la base, pas ton compte Ubuntu. Sur une base installée avec apt, <b>root</b> (MySQL) et <b>postgres</b> n\'ont souvent pas de mot de passe et sont refusés ici : crée un compte avec un mot de passe.</p>';
            return parent::loginForm();
        }
    };
}

include getenv('SETTINGER_ADMINER');
