import { getCognitoConfig } from "./config";

export interface Tokens {
  accessToken: string;
  idToken: string | null;
  refreshToken: string | null;
  expiresIn: number;
  // Epoch milliseconds computed from ExpiresIn when the token is received.
  // Kept in memory with the token and never written to browser storage.
  expiresAt?: number;
}

let currentTokens: Tokens | null = null;

function isExpired(tokens: Tokens): boolean {
  return tokens.expiresAt !== undefined && Date.now() >= tokens.expiresAt;
}

function expiryFromNow(expiresIn: number): number {
  const seconds = Number.isFinite(expiresIn) && expiresIn > 0 ? expiresIn : 3600;
  return Date.now() + seconds * 1000;
}

export function getAccessToken(): string | null {
  if (!currentTokens || isExpired(currentTokens)) return null;
  return currentTokens.accessToken;
}

export function getIdToken(): string | null {
  if (!currentTokens || isExpired(currentTokens)) return null;
  return currentTokens.idToken ?? null;
}

export function clearTokens(): void {
  currentTokens = null;
}

export async function signIn(email: string, password: string): Promise<Tokens> {
  const config = getCognitoConfig();
  if (!config) throw new Error("Authentication is not configured.");

  const endpoint = `https://cognito-idp.${config.region}.amazonaws.com/`;
  const body = {
    AuthFlow: "USER_PASSWORD_AUTH",
    ClientId: config.appClientId,
    AuthParameters: {
      USERNAME: email,
      PASSWORD: password,
    },
  };

  const response = await fetch(endpoint, {
    method: "POST",
    headers: {
      "Content-Type": "application/x-amz-json-1.1",
      "X-Amz-Target": "AWSCognitoIdentityProviderService.InitiateAuth",
    },
    body: JSON.stringify(body),
  });

  const text = await response.text();
  let parsed: any = null;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = null;
  }

  if (!response.ok) {
    const message = parsed?.message || parsed?.__type || `Sign-in failed (${response.status}).`;
    throw new Error(message);
  }

  const result = parsed?.AuthenticationResult;
  if (!result?.AccessToken) {
    // Handle challenge (MFA etc.) as unsupported for now.
    if (parsed?.ChallengeName) {
      throw new Error(`Additional challenge required: ${parsed.ChallengeName}. Not supported in this client.`);
    }
    throw new Error("Sign-in did not return an access token.");
  }

  const expiresIn = Number(result.ExpiresIn ?? 3600);
  currentTokens = {
    accessToken: result.AccessToken,
    idToken: result.IdToken ?? null,
    refreshToken: result.RefreshToken ?? null,
    expiresIn,
    expiresAt: expiryFromNow(expiresIn),
  };
  return currentTokens;
}

export async function refreshSession(): Promise<Tokens | null> {
  const config = getCognitoConfig();
  if (!config || !currentTokens?.refreshToken) return null;

  const endpoint = `https://cognito-idp.${config.region}.amazonaws.com/`;
  const body = {
    AuthFlow: "REFRESH_TOKEN_AUTH",
    ClientId: config.appClientId,
    AuthParameters: {
      REFRESH_TOKEN: currentTokens.refreshToken,
    },
  };

  const response = await fetch(endpoint, {
    method: "POST",
    headers: {
      "Content-Type": "application/x-amz-json-1.1",
      "X-Amz-Target": "AWSCognitoIdentityProviderService.InitiateAuth",
    },
    body: JSON.stringify(body),
  });

  const text = await response.text();
  let parsed: any = null;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = null;
  }

  if (!response.ok) return null;
  const result = parsed?.AuthenticationResult;
  if (!result?.AccessToken) return null;

  const expiresIn = Number(result.ExpiresIn ?? currentTokens.expiresIn);
  currentTokens = {
    accessToken: result.AccessToken,
    idToken: result.IdToken ?? currentTokens.idToken,
    refreshToken: currentTokens.refreshToken,
    expiresIn,
    expiresAt: expiryFromNow(expiresIn),
  };
  return currentTokens;
}