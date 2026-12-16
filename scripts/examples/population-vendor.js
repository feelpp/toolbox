// Entry point for the static viewer. See README.md for pinned build dependencies.
import '@kitware/vtk.js/Rendering/OpenGL/Profiles/Geometry'
import vtkActor from '@kitware/vtk.js/Rendering/Core/Actor'
import vtkMapper from '@kitware/vtk.js/Rendering/Core/Mapper'
import vtkColorTransferFunction from '@kitware/vtk.js/Rendering/Core/ColorTransferFunction'
import vtkGenericRenderWindow from '@kitware/vtk.js/Rendering/Misc/GenericRenderWindow'
import vtkDataArray from '@kitware/vtk.js/Common/Core/DataArray'
import vtkPolyData from '@kitware/vtk.js/Common/DataModel/PolyData'
import { unzipSync, strFromU8 } from 'fflate'

export {
  vtkActor,
  vtkMapper,
  vtkColorTransferFunction,
  vtkGenericRenderWindow,
  vtkDataArray,
  vtkPolyData,
  unzipSync,
  strFromU8,
}
