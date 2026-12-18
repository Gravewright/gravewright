"""Architecture-specific descriptors, computed in memory for every source map."""
import numpy as np
from scipy import ndimage

from .services import MapError

LEGACY_ALGORITHM = 'extra-trees-pixels-v3'
ALGORITHM = 'wall-ensemble-pixels-v4'
PROFILE_ALGORITHMS = (LEGACY_ALGORITHM, ALGORITHM)
FEATURE_COUNTS = {'straight': 25, 'organic': 26, 'hybrid': 34}


def specialize(base, architecture):
    if not isinstance(architecture, str) or architecture not in FEATURE_COUNTS:
        raise MapError('Invalid wall architecture.')
    # The first 17 legacy planes describe color and isotropic local texture.
    # Replace the legacy horizontal/vertical residuals with the chosen profile.
    planes = [base[..., :17]]
    gray = base[..., :3] @ np.array([.299, .587, .114], dtype=np.float32)
    if architecture in ('straight', 'hybrid'):
        for size in (9, 17):
            for kernel in (np.ones((1, size)), np.ones((size, 1)),
                           np.eye(size), np.fliplr(np.eye(size))):
                along = ndimage.correlate(gray, kernel/size, mode='nearest')
                planes.append((gray-along)[..., None])
    if architecture in ('organic', 'hybrid'):
        for sigma in (1, 2, 4):
            # Scale-normalized Hessian eigenvalues capture ridges and bends
            # without preferring a horizontal, vertical or diagonal direction.
            xx = ndimage.gaussian_filter(gray, sigma, order=(0, 2), mode='nearest') * sigma**2
            yy = ndimage.gaussian_filter(gray, sigma, order=(2, 0), mode='nearest') * sigma**2
            xy = ndimage.gaussian_filter(gray, sigma, order=(1, 1), mode='nearest') * sigma**2
            spread = np.sqrt((xx-yy)**2 + 4*xy**2)
            planes.extend([((xx+yy-spread)/2)[..., None], ((xx+yy+spread)/2)[..., None]])
            local = ndimage.gaussian_filter(gray, sigma, mode='nearest')
            planes.append((gray-local)[..., None])
    return np.concatenate(planes, axis=2)
