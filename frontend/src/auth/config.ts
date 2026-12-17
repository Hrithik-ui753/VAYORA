export interface CognitoConfig {
  region: string;
  userPoolId: string;
  appClientId: string;
  domain: string;
}

export function getCognitoConfig(): CognitoConfig | null {
  const region = (import.meta.env.VITE_COGNITO_REGION as string | undefined)?.trim() || "ap-south-1";
  const userPoolId = (import.meta.env.VITE_COGNITO_USER_POOL_ID as string | undefined)?.trim() || "";
  const appClientId = (import.meta.env.VITE_COGNITO_APP_CLIENT_ID as string | undefined)?.trim() || "";
  const domain = (import.meta.env.VITE_COGNITO_DOMAIN as string | undefined)?.trim() || "";
  if (!userPoolId || !appClientId) return null;
  return { region, userPoolId, appClientId, domain };
}

export function isAuthConfigured(): boolean {
  return getCognitoConfig() !== null;
}

// Local development without Cognito may rely on the backend's local owner
// fallback. Production builds always require a token and fail closed if Cognito
// configuration is missing; the backend remains the enforcement point.
export function isAuthRequired(): boolean {
  return isAuthConfigured() || Boolean(import.meta.env.PROD);
}