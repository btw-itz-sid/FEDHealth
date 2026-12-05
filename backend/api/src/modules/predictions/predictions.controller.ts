import { BadRequestException, Controller, Post, Get, Param, Body, Query, UseGuards, UseInterceptors, UploadedFile, Req, ParseUUIDPipe } from '@nestjs/common';
import { FileInterceptor } from '@nestjs/platform-express';
import { memoryStorage } from 'multer';
import { ApiTags, ApiOperation, ApiCookieAuth, ApiQuery } from '@nestjs/swagger';
import { PredictionsService } from './predictions.service';
import { JwtAuthGuard } from '../auth/guards/jwt-auth.guard';
import { CreatePredictionDto } from './dto/prediction.dto';
import { Request } from 'express';
import { ClinicalPredictionDto } from './dto/clinical-prediction.dto';
import { ComparePredictionsDto } from './dto/compare-predictions.dto';
import { IraqiPredictionDto } from './dto/iraqi-prediction.dto';

@ApiTags('Predictions')
@Controller('predictions')
@UseGuards(JwtAuthGuard)
@ApiCookieAuth()
export class PredictionsController {
  constructor(private readonly predictionsService: PredictionsService) {}

  @Post()
  @ApiOperation({ summary: 'Submit a diabetes risk assessment' })
  async create(@Body() dto: CreatePredictionDto, @Req() req: Request) {
    return this.predictionsService.create(dto, (req.user as any).id);
  }

  @Post('clinical')
  async createClinical(@Body() dto: ClinicalPredictionDto, @Req() req: Request) {
    return this.predictionsService.createClinical(dto, (req.user as any).id);
  }

  @Post('iraqi')
  async createIraqi(@Body() dto: IraqiPredictionDto, @Req() req: Request) {
    return this.predictionsService.createIraqi(dto, (req.user as any).id);
  }

  @Post(':id/explanation')
  async explanation(@Param('id', ParseUUIDPipe) id:string,@Req() req:Request) {
    return this.predictionsService.explainOwned(id,(req.user as any).id);
  }

  @Post('compare')
  @ApiOperation({ summary: 'Compare 2-4 released models on the same validated measurements' })
  async compare(@Body() dto: ComparePredictionsDto, @Req() req: Request) {
    return this.predictionsService.compare(dto, (req.user as any).id);
  }

  @Post('batch')
  @ApiOperation({ summary: 'Evaluate a bounded CSV or CSV-only ZIP using a released model without training' })
  @UseInterceptors(FileInterceptor('file', {
    storage: memoryStorage(),
    limits: { fileSize: 5 * 1024 * 1024, files: 1, fields: 1, parts: 2 },
    fileFilter: (_req, file, cb) => {
      if (!/\.(csv|zip)$/i.test(file.originalname)) return cb(new BadRequestException('Choose a CSV or CSV-only ZIP file'), false);
      cb(null, true);
    },
  }))
  async batch(@UploadedFile() file: Express.Multer.File, @Body('modelId') modelId: string, @Req() req: Request) {
    return this.predictionsService.evaluateBatch(file, modelId, (req.user as any).id);
  }

  @Get('model-info')
  async modelInfo() {
    return this.predictionsService.modelInfo();
  }

  @Get()
  @ApiOperation({ summary: 'Get own prediction history' })
  @ApiQuery({ name: 'page', required: false })
  @ApiQuery({ name: 'limit', required: false })
  async findAll(
    @Req() req: Request,
    @Query('page') page?: number,
    @Query('limit') limit?: number,
  ) {
    return this.predictionsService.findAllByUser((req.user as any).id, { page, limit });
  }

  @Get(':id')
  @ApiOperation({ summary: 'Get a specific prediction (own only)' })
  async findOne(@Param('id', ParseUUIDPipe) id: string, @Req() req: Request) {
    return this.predictionsService.findOneByUser(id, (req.user as any).id);
  }
}
