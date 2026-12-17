<?php
declare(strict_types=1);

require_once __DIR__ . '/Hyperdrive.php';

header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');

function apiResponse(int $status, array $data): never {
    http_response_code($status);
    echo json_encode($data, JSON_UNESCAPED_SLASHES);
    exit;
}

function requestData(): array {
    $raw = file_get_contents('php://input');
    $data = json_decode($raw ?: '{}', true);
    return is_array($data) ? $data : [];
}

function bearerToken(): ?string {
    $header = $_SERVER['HTTP_AUTHORIZATION'] ?? '';
    if (preg_match('/Bearer\s+(.+)/i', $header, $matches)) {
        return trim($matches[1]);
    }
    return null;
}

function firebaseUser(): array {
    $idToken = bearerToken();
    $apiKey = getenv('FIREBASE_WEB_API_KEY') ?: '';

    if (!$idToken || !$apiKey) {
        apiResponse(401, ['error' => 'Firebase sign-in is required.']);
    }

    $url = 'https://identitytoolkit.googleapis.com/v1/accounts:lookup?key='
         . rawurlencode($apiKey);

    $payload = json_encode(['idToken' => $idToken]);

    $context = stream_context_create([
        'http' => [
            'method' => 'POST',
            'header' => "Content-Type: application/json\r\n",
            'content' => $payload,
            'timeout' => 12,
            'ignore_errors' => true
        ]
    ]);

    $response = @file_get_contents($url, false, $context);
    $result = json_decode($response ?: '', true);

    if (
        !is_array($result) ||
        empty($result['users'][0]['localId'])
    ) {
        apiResponse(401, ['error' => 'Firebase token is invalid or expired.']);
    }

    return $result['users'][0];
}

function base64UrlEncode(string $value): string {
    return rtrim(strtr(base64_encode($value), '+/', '-_'), '=');
}

function liveKitToken(string $uid, string $room, bool $canPublish): string {
    $apiKey = getenv('LIVEKIT_API_KEY') ?: '';
    $secret = getenv('LIVEKIT_API_SECRET') ?: '';

    if (!$apiKey || !$secret) {
        throw new RuntimeException('LiveKit credentials are not configured.');
    }

    $now = time();

    $header = [
        'alg' => 'HS256',
        'typ' => 'JWT'
    ];

    $payload = [
        'iss' => $apiKey,
        'sub' => $uid,
        'nbf' => $now - 5,
        'exp' => $now + 1800,
        'video' => [
            'room' => $room,
            'roomJoin' => true,
            'canPublish' => $canPublish,
            'canPublishData' => false,
            'canSubscribe' => true
        ]
    ];

    $unsigned = base64UrlEncode(json_encode($header))
              . '.'
              . base64UrlEncode(json_encode($payload));

    $signature = hash_hmac('sha256', $unsigned, $secret, true);

    return $unsigned . '.' . base64UrlEncode($signature);
}

function liveKitUrl(): string {
    $url = trim(getenv('LIVEKIT_URL') ?: '');

    if (!preg_match('/^wss:\/\/[a-zA-Z0-9.-]+(?::[0-9]+)?$/', $url)) {
        throw new RuntimeException('LIVEKIT_URL must be a valid wss:// URL.');
    }

    return $url;
}

function getStream(PDO $db, string $id): ?array {
    $stmt = $db->prepare(
        'SELECT * FROM public.streams WHERE id = :id LIMIT 1'
    );
    $stmt->execute(['id' => $id]);
    $row = $stmt->fetch(PDO::FETCH_ASSOC);

    return $row ?: null;
}

try {
    $db = getDB();
    $data = requestData();
    $action = (string)($data['action'] ?? $_GET['action'] ?? '');

    // Public live listings.
    if ($action === 'list') {
        $stmt = $db->query("
            SELECT
                s.id,
                s.title,
                s.description,
                s.category,
                s.thumbnail,
                s.is_live,
                s.viewers,
                s.created_at,
                cp.username,
                cp.avatar_url
            FROM public.streams s
            LEFT JOIN public.community_profiles cp
                ON cp.firebase_uid = s.firebase_uid
            WHERE s.is_live IS TRUE
            ORDER BY s.created_at DESC
        ");

        apiResponse(200, ['streams' => $stmt->fetchAll(PDO::FETCH_ASSOC)]);
    }

    // All actions below require a verified Firebase user.
    $firebase = firebaseUser();
    $uid = $firebase['localId'];

    // The current user's own listings, including offline ones.
    if ($action === 'mine') {
        $stmt = $db->prepare("
            SELECT id, title, description, category, is_live,
                   created_at, ended_at
            FROM public.streams
            WHERE firebase_uid = :uid
            ORDER BY created_at DESC
            LIMIT 50
        ");
        $stmt->execute(['uid' => $uid]);

        apiResponse(200, ['streams' => $stmt->fetchAll(PDO::FETCH_ASSOC)]);
    }

    // Create a listing, initially offline.
    if ($action === 'create') {
        $title = trim((string)($data['title'] ?? ''));
        $description = trim((string)($data['description'] ?? ''));
        $category = (string)($data['category'] ?? 'talk');

        $allowed = ['music', 'talk', 'gaming', 'selling'];

        if ($title === '' || mb_strlen($title) > 150) {
            apiResponse(422, ['error' => 'Enter a title of up to 150 characters.']);
        }

        if (!in_array($category, $allowed, true)) {
            apiResponse(422, ['error' => 'Invalid stream category.']);
        }

        if (mb_strlen($description) > 2000) {
            apiResponse(422, ['error' => 'Description is too long.']);
        }

        $room = 'shack_' . bin2hex(random_bytes(16));

        $stmt = $db->prepare("
            INSERT INTO public.streams
                (firebase_uid, title, description, category,
                 provider, provider_room, is_live, viewers)
            VALUES
                (:uid, :title, :description, :category,
                 'livekit', :room, FALSE, 0)
            RETURNING id, title, description, category, is_live, created_at
        ");

        $stmt->execute([
            'uid' => $uid,
            'title' => $title,
            'description' => $description,
            'category' => $category,
            'room' => $room
        ]);

        apiResponse(201, ['stream' => $stmt->fetch(PDO::FETCH_ASSOC)]);
    }

    $streamId = trim((string)($data['stream_id'] ?? ''));

    if ($streamId === '') {
        apiResponse(422, ['error' => 'A stream ID is required.']);
    }

    $stream = getStream($db, $streamId);

    if (!$stream) {
        apiResponse(404, ['error' => 'Stream not found.']);
    }

    // Start a broadcast. Only its owner can publish.
    if ($action === 'start') {
        if (!hash_equals((string)$stream['firebase_uid'], $uid)) {
            apiResponse(403, ['error' => 'Only the host can start this broadcast.']);
        }

        if (empty($stream['provider_room'])) {
            apiResponse(409, ['error' => 'This listing has no provider room.']);
        }

        $stmt = $db->prepare("
            UPDATE public.streams
            SET is_live = TRUE, ended_at = NULL, updated_at = NOW()
            WHERE id = :id AND firebase_uid = :uid
        ");
        $stmt->execute(['id' => $streamId, 'uid' => $uid]);

        $token = liveKitToken($uid, $stream['provider_room'], true);

        apiResponse(200, [
            'serverUrl' => liveKitUrl(),
            'token' => $token,
            'role' => 'host'
        ]);
    }

    // Join a live broadcast. This token cannot publish audio/video.
    if ($action === 'join') {
        if ($stream['is_live'] !== true && $stream['is_live'] !== 't' && $stream['is_live'] !== 1) {
            apiResponse(409, ['error' => 'This broadcast is not live.']);
        }

        $token = liveKitToken($uid, $stream['provider_room'], false);

        apiResponse(200, [
            'serverUrl' => liveKitUrl(),
            'token' => $token,
            'role' => 'viewer'
        ]);
    }

    // End a broadcast. Only its owner can end it.
    if ($action === 'end') {
        if (!hash_equals((string)$stream['firebase_uid'], $uid)) {
            apiResponse(403, ['error' => 'Only the host can end this broadcast.']);
        }

        $stmt = $db->prepare("
            UPDATE public.streams
            SET is_live = FALSE, ended_at = NOW(), updated_at = NOW()
            WHERE id = :id AND firebase_uid = :uid
        ");
        $stmt->execute(['id' => $streamId, 'uid' => $uid]);

        apiResponse(200, ['message' => 'Broadcast ended.']);
    }

    apiResponse(400, ['error' => 'Unknown action.']);

} catch (Throwable $e) {
    error_log('Live stream API: ' . $e->getMessage());
    apiResponse(500, ['error' => 'The streaming service encountered an error.']);
}